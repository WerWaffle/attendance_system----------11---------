import calendar
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Set, Tuple

import requests
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from config import CALENDAR_API_BASE
from database_models import AttendanceRecord, DATABASE_URL, Employee
from dependencies import get_db
from routers.employees import get_full_name

router = APIRouter()

def show_active_filters(emp_id_int, date_from, date_to, employees):
    """Отображает активные фильтры"""
    if not (emp_id_int or date_from or date_to):
        return ""
    
    filters = []
    if emp_id_int:
        emp = next((e for e in employees if e.id == emp_id_int), None)
        if emp:
            full_name = get_full_name(emp)
            filters.append(f"Сотрудник: {full_name}")
    
    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d')
            filters.append(f"С: {date_from_obj.strftime('%d.%m.%Y')}")
        except:
            filters.append(f"С: {date_from}")
    
    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d')
            filters.append(f"По: {date_to_obj.strftime('%d.%m.%Y')}")
        except:
            filters.append(f"По: {date_to}")
    
    return f"""
    <div class="active-filters">
        <i class="fas fa-filter"></i>
        <strong>Активные фильтры:</strong> {' • '.join(filters)}
        <a href="/" style="margin-left: auto; color: #856404; text-decoration: none;">
            <i class="fas fa-times"></i> Сбросить все
        </a>
    </div>
    """

class AttendanceRecordBase(BaseModel):
    employee_id: int
    time_in: datetime
    time_out: Optional[datetime] = None

class AttendanceRecordCreate(AttendanceRecordBase):
    pass

class AttendanceRecordUpdate(BaseModel):
    employee_id: Optional[int] = None
    time_in: Optional[datetime] = None
    time_out: Optional[datetime] = None

class AttendanceRecordResponse(AttendanceRecordBase):
    id: int
    employee_name: str
    
    class Config:
        from_attributes = True

def calculate_work_duration(time_in, time_out):
    """Рассчитывает рабочее время с учетом обеденного перерыва"""
    if not time_out or not time_in:
        return None, None
    
    # Определяем день недели (0 - понедельник, 4 - пятница)
    weekday = time_in.weekday()
    
    # Вычитаем обед в зависимости от дня
    if weekday < 4:  # ПН-ЧТ
        lunch_minutes = 45
    elif weekday == 4:  # ПТ
        lunch_minutes = 60
    else:  # СБ-ВС (выходные)
        lunch_minutes = 0
    
    # Общая продолжительность в секундах
    total_seconds = (time_out - time_in).total_seconds()
    
    # Вычитаем обед
    work_seconds = total_seconds - (lunch_minutes * 60)
    
    # Если время отрицательное (пришли на 30 минут и ушли), то ставим 0
    if work_seconds < 0:
        work_seconds = 0
    
    hours = int(work_seconds // 3600)
    minutes = int((work_seconds % 3600) // 60)
    
    return hours, minutes, lunch_minutes, weekday

@router.get("/", response_class=HTMLResponse)
def show_attendance_table(
    request: Request,
    db: Session = Depends(get_db),
    employee_id: Optional[str] = Query(None, description="ID сотрудника"),
    date_from: Optional[str] = Query(None, description="Дата с (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Дата по (YYYY-MM-DD)"),
    sort_by: str = Query("date_desc", description="Тип сортировки"),
    page: int = Query(1, description="Номер страницы", ge=1),
    per_page: int = Query(20, description="Записей на странице", ge=1, le=100)
):
    """Отображает все записи посещаемости в виде HTML-таблицы с фильтрацией и пагинацией"""
    
    # ============ ПРЕОБРАЗОВАНИЕ employee_id ============
    emp_id_int = None
    if employee_id and employee_id not in ["", "null", "None"]:
        try:
            emp_id_int = int(employee_id)
        except (ValueError, TypeError):
            emp_id_int = None
    # ===================================================
    
    # Базовый запрос
    query = db.query(AttendanceRecord).join(Employee)
    
    # Применяем фильтры
    if emp_id_int:
        query = query.filter(AttendanceRecord.employee_id == emp_id_int)
    
    if date_from:
        date_from_dt = datetime.strptime(date_from, '%Y-%m-%d')
        query = query.filter(AttendanceRecord.time_in >= date_from_dt)
    
    if date_to:
        date_to_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
        query = query.filter(AttendanceRecord.time_in < date_to_dt)
    
    # Применяем сортировку
    if sort_by == "date_desc":
        query = query.order_by(AttendanceRecord.time_in.desc())
    elif sort_by == "date_asc":
        query = query.order_by(AttendanceRecord.time_in.asc())
    elif sort_by == "employee_asc":
        query = query.order_by(Employee.last_name, Employee.first_name, AttendanceRecord.time_in.desc())
    elif sort_by == "employee_desc":
        query = query.order_by(Employee.last_name.desc(), Employee.first_name.desc(), AttendanceRecord.time_in.desc())
    elif sort_by == "duration_desc":
        query = query.order_by(
            (AttendanceRecord.time_out - AttendanceRecord.time_in).desc().nullslast()
        )
    
    # === ПАГИНАЦИЯ ===
    total_records = query.count()
    offset = (page - 1) * per_page
    records = query.offset(offset).limit(per_page).all()
    total_pages = (total_records + per_page - 1) // per_page
    
    # Определяем диапазон отображаемых страниц
    visible_pages = 5
    start_page = max(1, page - visible_pages // 2)
    end_page = min(total_pages, start_page + visible_pages - 1)
    if end_page - start_page + 1 < visible_pages:
        start_page = max(1, end_page - visible_pages + 1)
    # =================
    
    # Получаем всех сотрудников (сортировка по ID)
    employees = db.query(Employee).order_by(Employee.id).all()
    
    # Названия дней недели
    days_ru = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']
    
    # Функция для построения URL
    def build_url(new_page=None, new_per_page=None):
        params = []
        if employee_id:
            params.append(f"employee_id={employee_id}")
        if date_from:
            params.append(f"date_from={date_from}")
        if date_to:
            params.append(f"date_to={date_to}")
        if sort_by:
            params.append(f"sort_by={sort_by}")
        if new_page is not None:
            params.append(f"page={new_page}")
        elif page != 1:
            params.append(f"page={page}")
        if new_per_page is not None:
            params.append(f"per_page={new_per_page}")
        elif per_page != 20:
            params.append(f"per_page={per_page}")
        
        return "/?" + "&".join(params) if params else "/"
    
    # ПОЛНЫЙ HTML
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Таблица посещаемости</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            * {{
                box-sizing: border-box;
                margin: 0;
                padding: 0;
            }}
            
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                line-height: 1.6;
                color: #333;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
                padding: 20px;
            }}
            
            .container {{
                max-width: 1400px;
                margin: 0 auto;
                background: white;
                border-radius: 15px;
                overflow: hidden;
                box-shadow: 0 20px 40px rgba(0,0,0,0.1);
            }}
            
            .header {{
                background: linear-gradient(135deg, #4CAF50 0%, #2E7D32 100%);
                color: white;
                padding: 30px;
            }}
            
            .header-top {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 15px;
                flex-wrap: wrap;
                gap: 20px;
            }}
            
            .header h1 {{
                font-size: 2.5rem;
                display: flex;
                align-items: center;
                gap: 15px;
            }}
            
            .nav-tabs {{
                display: flex;
                background: rgba(255,255,255,0.1);
                border-radius: 10px;
                overflow: hidden;
            }}
            
            .nav-tab {{
                padding: 12px 25px;
                color: white;
                text-decoration: none;
                font-weight: 500;
                transition: background 0.3s;
                display: flex;
                align-items: center;
                gap: 8px;
                height: 48px;
                line-height: 1;
                white-space: nowrap;
            }}
            
            .nav-tab:hover {{
                background: rgba(255,255,255,0.2);
            }}
            
            .nav-tab.active {{
                background: rgba(255,255,255,0.3);
                font-weight: 600;
            }}
            
            .filter-status {{
                background: #e8f5e9;
                padding: 10px 20px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 15px;
                font-size: 0.95rem;
                flex-wrap: wrap;
                min-height: 52px;
            }}
            
            .filter-badge {{
                background: #4CAF50;
                color: white;
                padding: 4px 12px;
                border-radius: 20px;
                font-weight: bold;
                font-size: 0.9rem;
            }}
            
            .pagination-info {{
                display: flex;
                gap: 15px;
                align-items: center;
            }}
            
            .controls {{
                padding: 20px;
                background: #f5f5f5;
                display: flex;
                gap: 10px;
                flex-wrap: wrap;
                align-items: center;
                min-height: 88px;
            }}
            
            .btn {{
                padding: 12px 24px;
                border: none;
                border-radius: 8px;
                cursor: pointer;
                font-size: 1rem;
                font-weight: 600;
                transition: all 0.3s ease;
                text-decoration: none;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                height: 48px;
                line-height: 1;
                white-space: nowrap;
                box-sizing: border-box;
            }}
            
            .btn-primary {{
                background: #4CAF50;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #45a049;
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(76, 175, 80, 0.3);
            }}
            
            .btn-secondary {{
                background: #2196F3;
                color: white;
            }}
            
            .btn-secondary:hover {{
                background: #0b7dda;
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(33, 150, 243, 0.3);
            }}
            
            a.btn {{
                height: 48px;
                padding: 12px 24px;
                line-height: 1;
            }}
            
            .btn-icon {{
                text-decoration: none;
                padding: 8px;
                border-radius: 4px;
                transition: background 0.3s;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                width: 36px;
                height: 36px;
            }}
            
            .btn-icon:hover {{
                background: rgba(33, 150, 243, 0.1);
            }}
            
            .btn-filter {{
                background: #4CAF50;
                color: white;
                padding: 10px 20px;
                border: none;
                border-radius: 6px;
                cursor: pointer;
                font-weight: 600;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                height: 42px;
                line-height: 1;
                white-space: nowrap;
            }}
            
            .btn-reset {{
                background: #6c757d;
                color: white;
                padding: 10px 20px;
                border: none;
                border-radius: 6px;
                cursor: pointer;
                font-weight: 600;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                height: 42px;
                line-height: 1;
                white-space: nowrap;
                text-decoration: none;
            }}
            
            .btn-pagination {{
                padding: 8px 12px;
                border: 1px solid #dee2e6;
                background: white;
                color: #495057;
                text-decoration: none;
                border-radius: 4px;
                transition: all 0.2s;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                height: 38px;
                min-width: 38px;
            }}
            
            .btn-pagination:hover {{
                background: #e9ecef;
                border-color: #adb5bd;
            }}
            
            .btn-pagination.active {{
                background: #4CAF50;
                color: white;
                border-color: #4CAF50;
            }}
            
            .btn-pagination.disabled {{
                color: #6c757d;
                pointer-events: none;
                background: #e9ecef;
                border-color: #dee2e6;
            }}
            
            .filters-section {{
                background: white;
                padding: 20px;
                border-bottom: 1px solid #dee2e6;
            }}
            
            .filters-form {{
                display: flex;
                flex-wrap: wrap;
                gap: 15px;
                align-items: flex-end;
            }}
            
            .filter-group {{
                flex: 1 1 200px;
            }}
            
            .filter-group label {{
                display: block;
                margin-bottom: 5px;
                font-size: 0.9rem;
                color: #6c757d;
                font-weight: 600;
            }}
            
            .filter-control {{
                width: 100%;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 0.95rem;
                height: 42px;
            }}
            
            .filter-control:focus {{
                border-color: #4CAF50;
                outline: none;
                box-shadow: 0 0 0 3px rgba(76, 175, 80, 0.1);
            }}
            
            .filter-actions {{
                display: flex;
                gap: 10px;
                align-items: center;
            }}
            
            .active-filters {{
                background: #fff3cd;
                border: 1px solid #ffeeba;
                color: #856404;
                padding: 12px 20px;
                margin: 0 20px 20px 20px;
                border-radius: 8px;
                display: flex;
                align-items: center;
                gap: 10px;
                min-height: 52px;
            }}
            
            .table-container {{
                overflow-x: auto;
                padding: 20px;
            }}
            
            table {{
                width: 100%;
                border-collapse: collapse;
                min-width: 800px;
            }}
            
            th {{
                background: #f8f9fa;
                color: #495057;
                font-weight: 600;
                padding: 16px;
                text-align: left;
                border-bottom: 2px solid #dee2e6;
                position: sticky;
                top: 0;
            }}
            
            td {{
                padding: 14px 16px;
                border-bottom: 1px solid #e9ecef;
                vertical-align: middle;
            }}
            
            tr:hover {{
                background-color: #f8f9fa;
            }}
            
            .status-present {{
                color: #4CAF50;
                font-weight: bold;
            }}
            
            .status-absent {{
                color: #f44336;
                font-weight: bold;
            }}

            .status-overworking {{
                color: #FF9800;
                font-weight: bold;
            }}

            .status-holiday {{
                color: #4B2BDE;
                font-weight: bold;
            }}

            .status-working {{
                color: #A8ABAA;
                font-weight: bold;
            }}
            
            .duration {{
                background: #e3f2fd;
                padding: 6px 12px;
                border-radius: 4px;
                font-weight: 500;
                display: inline-block;
                font-size: 1rem;
            }}
            
            .time-only {{
                font-family: monospace;
                font-size: 1.1rem;
                font-weight: 500;
            }}
            
            .day-name {{
                font-size: 0.8rem;
                color: #6c757d;
                font-weight: normal;
            }}
            
            .no-data {{
                text-align: center;
                padding: 60px 20px;
                color: #6c757d;
            }}
            
            .no-data h2 {{
                font-size: 2rem;
                margin-bottom: 20px;
                color: #495057;
            }}
            
            .pagination-section {{
                padding: 20px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 15px;
                border-top: 1px solid #dee2e6;
                min-height: 80px;
            }}
            
            .pagination {{
                display: flex;
                gap: 5px;
                align-items: center;
                flex-wrap: wrap;
            }}
            
            .per-page-selector {{
                display: flex;
                align-items: center;
                gap: 10px;
            }}
            
            .per-page-selector select {{
                padding: 6px 10px;
                border: 1px solid #ced4da;
                border-radius: 4px;
                font-size: 0.9rem;
                height: 38px;
            }}
            
            .footer {{
                text-align: center;
                padding: 20px;
                color: #6c757d;
                background: #f8f9fa;
                border-top: 1px solid #dee2e6;
            }}
            
            @media (max-width: 768px) {{
                .header h1 {{
                    font-size: 1.8rem;
                }}
                
                .btn {{
                    height: 44px;
                    padding: 10px 16px;
                    font-size: 0.95rem;
                }}
                
                a.btn {{
                    height: 44px;
                }}
                
                .btn-filter, .btn-reset {{
                    height: 40px;
                    padding: 8px 16px;
                }}
                
                .controls {{
                    justify-content: center;
                }}
                
                .container {{
                    margin: 10px;
                    border-radius: 10px;
                }}
                
                .filters-form {{
                    flex-direction: column;
                }}
                
                .filter-group {{
                    width: 100%;
                }}
                
                .pagination-section {{
                    flex-direction: column;
                    align-items: center;
                }}
            }}
        </style>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-top">
                    <h1><i class="fas fa-clipboard-list"></i> Таблица посещаемости</h1>
                    <div class="nav-tabs">
                        <a href="/" class="nav-tab active">
                            <i class="fas fa-clipboard-list"></i> Посещаемость
                        </a>
                        <a href="/attendance/summary" class="nav-tab">
                            <i class="fas fa-chart-pie"></i> Общее время
                        </a>
                        <a href="/employees" class="nav-tab">
                            <i class="fas fa-users"></i> Сотрудники
                        </a>
                        <a href="/devices" class="nav-tab">
                            <i class="fas fa-network-wired"></i> Устройства
                        </a>
                        <a href="/sync" class="nav-tab">
                            <i class="fas fa-sync-alt"></i> Синхронизация
                        </a>
                    </div>
                </div>
            </div>
            
            <div class="filter-status">
                <div>
                    <span><i class="fas fa-filter"></i> Фильтр:</span>
                    <span class="filter-badge">{'Активен' if emp_id_int or date_from or date_to else 'Выкл'}</span>
                </div>
                <div class="pagination-info">
                    <span><i class="fas fa-database"></i> Записей: {total_records}</span>
                    <span><i class="fas fa-eye"></i> Показано: {len(records)}</span>
                    <span><i class="fas fa-layers"></i> Страница: {page}/{total_pages if total_pages > 0 else 1}</span>
                </div>
            </div>
            
            <div class="filters-section">
                <form method="get" action="/" class="filters-form">
                    <input type="hidden" name="page" value="1">
                    <input type="hidden" name="per_page" value="{per_page}">
                    
                    <div class="filter-group">
                        <label><i class="fas fa-user"></i> Сотрудник</label>
                        <select name="employee_id" class="filter-control">
                            <option value="">Все сотрудники</option>
    """
    
    for emp in employees:
        full_name = get_full_name(emp)
        selected = "selected" if emp_id_int and emp.id == emp_id_int else ""
        html_content += f"""
                            <option value="{emp.id}" {selected}>{full_name} (ID: {emp.id})</option>
        """
    
    html_content += f"""
                        </select>
                    </div>
                    
                    <div class="filter-group">
                        <label><i class="fas fa-calendar"></i> Дата с</label>
                        <input type="date" name="date_from" class="filter-control" value="{date_from or ''}">
                    </div>
                    
                    <div class="filter-group">
                        <label><i class="fas fa-calendar"></i> Дата по</label>
                        <input type="date" name="date_to" class="filter-control" value="{date_to or ''}">
                    </div>
                    
                    <div class="filter-group">
                        <label><i class="fas fa-sort"></i> Сортировка</label>
                        <select name="sort_by" class="filter-control">
                            <option value="date_desc" {"selected" if sort_by == "date_desc" else ""}>Сначала новые</option>
                            <option value="date_asc" {"selected" if sort_by == "date_asc" else ""}>Сначала старые</option>
                            <option value="employee_asc" {"selected" if sort_by == "employee_asc" else ""}>По сотруднику (А-Я)</option>
                            <option value="employee_desc" {"selected" if sort_by == "employee_desc" else ""}>По сотруднику (Я-А)</option>
                            <option value="duration_desc" {"selected" if sort_by == "duration_desc" else ""}>По длительности</option>
                        </select>
                    </div>
                    
                    <div class="filter-actions">
                        <button type="submit" class="btn-filter">
                            <i class="fas fa-search"></i> Применить
                        </button>
                        <a href="/" class="btn-reset">
                            <i class="fas fa-times"></i> Сбросить
                        </a>
                    </div>
                </form>
            </div>
            
            {show_active_filters(emp_id_int, date_from, date_to, employees)}
            
            <div class="controls">
                <button onclick="location.reload()" class="btn btn-primary">
                    <i class="fas fa-sync-alt"></i> Обновить
                </button>
                <a href="/attendance/add" class="btn btn-primary">
                    <i class="fas fa-plus"></i> Добавить запись
                </a>
            </div>
            
            <div class="table-container">
    """
    
    if records:
        holidays_by_year: Dict[int, Set[date]] = {}
        short_days_by_year: Dict[int, Set[date]] = {}
        day_info_by_date: Dict[date, Dict] = {}

        def get_special_days(year: int) -> Tuple[Set[date], Set[date]]:
            if year not in holidays_by_year:
                holidays, short_days = get_holidays_and_short_days(
                    year,
                    month=None,
                )
                holidays_by_year[year] = holidays
                short_days_by_year[year] = short_days
            return holidays_by_year[year], short_days_by_year[year]

        def get_day_info(current_date: date) -> Dict:
            if current_date not in day_info_by_date:
                day_info_by_date[current_date] = get_calendar_day_info(current_date)
            return day_info_by_date[current_date]

        html_content += """
                <table>
                    <thead>
                        <tr>
                            <th><i class="fas fa-user"></i> Сотрудник / День</th>
                            <th><i class="fas fa-sign-in-alt"></i> Приход</th>
                            <th><i class="fas fa-sign-out-alt"></i> Уход</th>
                            <th><i class="fas fa-hourglass-half"></i> Рабочее время</th>
                            <th><i class="fas fa-chart-bar"></i> Статус</th>
                            <th><i class="fas fa-tools"></i> Действия</th>
                        </tr>
                    </thead>
                    <tbody>
        """
        
        for record in records:
            time_in_only = record.time_in.strftime('%H:%M') if record.time_in else "-"
            time_out_only = record.time_out.strftime('%H:%M') if record.time_out else "-"
            weekday = record.time_in.weekday() if record.time_in else 0
            record_date = record.time_in.date() if record.time_in else None
            record_holidays, record_short_days = set(), set()
            if record_date:
                record_holidays, record_short_days = get_special_days(record_date.year)
            is_holiday = record_date in record_holidays if record_date else False
            is_short_day = record_date in record_short_days if record_date else False
            if record_date:
                day_info = get_day_info(record_date)
                is_working_day_from_api = day_info.get("is_working_day")
                if is_working_day_from_api is not None:
                    is_holiday = not is_working_day_from_api
                if day_info.get("is_short_day"):
                    is_short_day = True
             
            if record.time_out and record.time_in:
                hours, minutes, lunch_minutes, weekday = calculate_work_duration(record.time_in, record.time_out)
                
                if hours is not None:
                    duration_str = f"{hours} ч {minutes} мин"
                    total_work_minutes = hours * 60 + minutes
                    
                    # Определяем норму рабочего времени в зависимости от дня недели
                    if weekday < 4:  # ПН-ЧТ
                        full_day_minutes = 8 * 60 + 15  # 8 часов 15 минут
                    elif weekday == 4:  # ПТ
                        full_day_minutes = 7 * 60  # 7 часов
                    else:  # СБ-ВС
                        full_day_minutes = 0

                    if is_short_day and full_day_minutes > 0:
                        full_day_minutes = max(full_day_minutes - 60, 0)

                    is_non_working_day = weekday >= 5 or is_holiday
                     
                    # Определяем статус на основе нормы для этого дня
                    if is_non_working_day:
                        if total_work_minutes > 0:
                            status = f"<span class='status-holiday'><i class='fas fa-calendar-week'></i> Работа в выходной/праздник</span>"
                        else:
                            status = "<span class='status-absent'><i class='fas fa-bed'></i> Выходной/праздник</span>"
                    elif total_work_minutes >= full_day_minutes:
                        overtime = total_work_minutes - full_day_minutes
                        if overtime > 5:  # Небольшая погрешность (5 минут)
                            overtime_hours = overtime // 60
                            overtime_minutes = overtime % 60
                            status = f"<span class='status-overworking'><i class='fas fa-exclamation-triangle'></i> Переработка {overtime_hours} ч {overtime_minutes} мин</span>"
                        else:
                            status = f"<span class='status-present'><i class='fas fa-check-circle'></i> Полный день</span>"
                    else:
                        remaining = full_day_minutes - total_work_minutes
                        if remaining > 5:  # Небольшая погрешность
                            remaining_hours = remaining // 60
                            remaining_minutes = remaining % 60
                            status = f"<span class='status-absent'><i class='fas fa-clock'></i> Недоработка {remaining_hours} ч {remaining_minutes} мин</span>"
                        else:
                            status = f"<span class='status-present'><i class='fas fa-check-circle'></i> Полный день</span>"
                else:
                    duration_str = "-"
                    status = "<span class='status-absent'><i class='fas fa-exclamation-circle'></i> Ошибка расчета</span>"
            else:
                duration_str = "-"
                status = "<span class='status-working'><i class='fas fa-running'></i> На работе</span>"
            
            row_class = "even" if record.id % 2 == 0 else ""
            day_name = days_ru[record.time_in.weekday()] if record.time_in else ""
            date_str = record.time_in.strftime('%d.%m.%Y') if record.time_in else ""
            
            html_content += f"""
                        <tr class="{row_class}">
                            <td>
                                <i class="fas fa-user-circle"></i> <strong>{get_full_name(record.employee)}</strong><br>
                                <span class="day-name"><i class="far fa-calendar-alt"></i> {day_name}, {date_str}</span>
                            </td>
                            <td><span class="time-only"><i class="fas fa-arrow-right" style="color: #4CAF50;"></i> {time_in_only}</span></td>
                            <td><span class="time-only"><i class="fas fa-arrow-left" style="color: #f44336;"></i> {time_out_only}</span></td>
                            <td>
                                <span class="duration">{duration_str}</span>
                            </td>
                            <td>{status}</td>
                            <td>
                                <a href="/attendance/edit/{record.id}" class="btn-icon" title="Редактировать">
                                    <i class="fas fa-edit" style="color: #2196F3;"></i>
                                </a>
                                <form action="/attendance/delete/{record.id}" method="post" style="display: inline;" 
                                      onsubmit="return confirm('Вы уверены, что хотите удалить эту запись?')">
                                    <button type="submit" class="btn-icon" title="Удалить" 
                                            style="background: none; border: none; cursor: pointer; padding: 8px; margin: 0; font-size: inherit;">
                                        <i class="fas fa-trash" style="color: #dc3545;"></i>
                                    </button>
                                </form>
                            </td>
                        </tr>
            """
        
        html_content += """
                    </tbody>
                </table>
        """
    else:
        html_content += """
                <div class="no-data">
                    <h2><i class="fas fa-database"></i> Нет записей</h2>
                    <p>По заданным критериям ничего не найдено.</p>
                    <p style="margin-top: 20px;">
                        <button type="button" class="btn btn-secondary no-print" onclick="window.print()">
                            <i class="fas fa-print"></i> ????????????
                        </button>
                        <a href="/attendance/add" class="btn btn-primary" style="margin-left: 10px;">
                            <i class="fas fa-plus"></i> Добавить запись
                        </a>
                    </p>
                </div>
        """
    
    # Секция пагинации
    if total_pages > 1:
        html_content += f"""
            </div>  <!-- Закрываем table-container -->
            
            <div class="pagination-section">
                <div class="per-page-selector">
                    <label for="per_page">Показывать по:</label>
                    <select id="per_page" onchange="window.location.href=this.value">
                """
        
        per_page_options = [10, 20, 50, 100]
        for option in per_page_options:
            selected = "selected" if per_page == option else ""
            url = build_url(new_page=1, new_per_page=option)
            html_content += f'<option value="{url}" {selected}>{option}</option>'
        
        html_content += f"""
                    </select>
                </div>
                
                <div class="pagination">
                    <a href="{build_url(new_page=1)}" class="btn-pagination {'disabled' if page == 1 else ''}">
                        <i class="fas fa-angle-double-left"></i>
                    </a>
                    
                    <a href="{build_url(new_page=page-1)}" class="btn-pagination {'disabled' if page == 1 else ''}">
                        <i class="fas fa-angle-left"></i>
                    </a>
        """
        
        for i in range(start_page, end_page + 1):
            active_class = "active" if i == page else ""
            html_content += f'<a href="{build_url(new_page=i)}" class="btn-pagination {active_class}">{i}</a>'
        
        html_content += f"""
                    <a href="{build_url(new_page=page+1)}" class="btn-pagination {'disabled' if page == total_pages else ''}">
                        <i class="fas fa-angle-right"></i>
                    </a>
                    
                    <a href="{build_url(new_page=total_pages)}" class="btn-pagination {'disabled' if page == total_pages else ''}">
                        <i class="fas fa-angle-double-right"></i>
                    </a>
                </div>
                
                <div class="pagination-info">
                    <span>Страница {page} из {total_pages}</span>
                </div>
            </div>
        """
    else:
        html_content += """
            </div>  <!-- Закрываем table-container -->
        """
    
    html_content += f"""
            <div class="footer">
                <p>© 2026 Система учета посещаемости • Версия 1.0.0</p>
            </div>
        </div>  <!-- Закрываем container -->
        
        <script>
            setTimeout(function() {{
                window.location.reload();
            }}, 30000);
            
            document.addEventListener('DOMContentLoaded', function() {{
                const rows = document.querySelectorAll('tr');
                rows.forEach(row => {{
                    row.addEventListener('mouseenter', function() {{
                        this.style.backgroundColor = '#f0f7ff';
                    }});
                    row.addEventListener('mouseleave', function() {{
                        this.style.backgroundColor = '';
                    }});
                }});
            }});
        </script>
    </body>
    </html>
    """
    
    return HTMLResponse(content=html_content)

def _build_attendance_form_html(employees, record: Optional[AttendanceRecord] = None, error: Optional[str] = None) -> str:
    is_edit = record is not None
    title = "?????????????? ?????? ?????????" if is_edit else "?????????? ?????? ?????????"
    action = f"/attendance/edit/{record.id}" if is_edit else "/attendance/add"
    time_in_value = record.time_in.strftime("%Y-%m-%dT%H:%M") if is_edit and record.time_in else ""
    time_out_value = record.time_out.strftime("%Y-%m-%dT%H:%M") if is_edit and record.time_out else ""
    selected_employee_id = record.employee_id if is_edit else None

    options = []
    for emp in employees:
        selected = "selected" if selected_employee_id == emp.id else ""
        options.append(f'<option value="{emp.id}" {selected}>{get_full_name(emp)}</option>')

    error_block = ""
    if error:
        error_block = f"""
        <div style="background:#ffebee;color:#b71c1c;padding:12px;border-radius:8px;margin-bottom:15px;">{error}</div>
        """

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>{title}</title>
        <style>
            body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f5f7fb; margin: 0; padding: 20px; }}
            .wrap {{ max-width: 720px; margin: 0 auto; background: white; border-radius: 12px; box-shadow: 0 8px 25px rgba(0,0,0,0.08); overflow: hidden; }}
            .head {{ background: #1976d2; color: white; padding: 20px; font-size: 1.3rem; font-weight: 600; }}
            .content {{ padding: 20px; }}
            label {{ display: block; margin-bottom: 8px; font-weight: 600; color: #333; }}
            .field {{ margin-bottom: 16px; }}
            select, input {{ width: 100%; box-sizing: border-box; padding: 10px; border: 1px solid #d0d7de; border-radius: 8px; font-size: 1rem; }}
            .actions {{ display: flex; gap: 10px; margin-top: 20px; }}
            .btn {{ display: inline-block; padding: 10px 16px; border-radius: 8px; text-decoration: none; border: none; cursor: pointer; font-size: 0.95rem; }}
            .btn-primary {{ background: #1976d2; color: white; }}
            .btn-secondary {{ background: #eceff1; color: #333; }}
        </style>
    </head>
    <body>
        <div class="wrap">
            <div class="head">{title}</div>
            <div class="content">
                {error_block}
                <form method="post" action="{action}">
                    <div class="field">
                        <label for="employee_id">?????????</label>
                        <select id="employee_id" name="employee_id" required>
                            {''.join(options)}
                        </select>
                    </div>
                    <div class="field">
                        <label for="time_in">????? ???????</label>
                        <input id="time_in" name="time_in" type="datetime-local" value="{time_in_value}" required>
                    </div>
                    <div class="field">
                        <label for="time_out">????? ?????</label>
                        <input id="time_out" name="time_out" type="datetime-local" value="{time_out_value}">
                    </div>
                    <div class="actions">
                        <button type="submit" class="btn btn-primary">?????????</button>
                        <a href="/" class="btn btn-secondary">??????</a>
                    </div>
                </form>
            </div>
        </div>
    </body>
    </html>
    """


@router.get("/attendance/add", response_class=HTMLResponse)
def add_attendance_form(db: Session = Depends(get_db)):
    employees = db.query(Employee).order_by(Employee.id).all()
    return HTMLResponse(content=_build_attendance_form_html(employees=employees))


@router.post("/attendance/add")
def add_attendance(
    db: Session = Depends(get_db),
    employee_id: int = Form(...),
    time_in: str = Form(...),
    time_out: Optional[str] = Form(None),
):
    try:
        time_in_dt = datetime.fromisoformat(time_in.replace("T", " "))
        time_out_dt = datetime.fromisoformat(time_out.replace("T", " ")) if time_out else None

        if time_out_dt and time_out_dt < time_in_dt:
            raise ValueError("????? ????? ?? ????? ???? ?????? ??????? ???????")

        record = AttendanceRecord(employee_id=employee_id, time_in=time_in_dt, time_out=time_out_dt)
        db.add(record)
        db.commit()
        return RedirectResponse(url="/", status_code=303)
    except Exception as e:
        db.rollback()
        employees = db.query(Employee).order_by(Employee.id).all()
        return HTMLResponse(
            content=_build_attendance_form_html(employees=employees, error=f"?????? ??????????: {str(e)}"),
            status_code=400,
        )


@router.get("/attendance/edit/{record_id}", response_class=HTMLResponse)
def edit_attendance_form(record_id: int, db: Session = Depends(get_db)):
    record = db.query(AttendanceRecord).filter(AttendanceRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="?????? ????????? ?? ???????")

    employees = db.query(Employee).order_by(Employee.id).all()
    return HTMLResponse(content=_build_attendance_form_html(employees=employees, record=record))


@router.post("/attendance/edit/{record_id}")
def edit_attendance(
    record_id: int,
    db: Session = Depends(get_db),
    employee_id: int = Form(...),
    time_in: str = Form(...),
    time_out: Optional[str] = Form(None),
):
    record = db.query(AttendanceRecord).filter(AttendanceRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="?????? ????????? ?? ???????")

    try:
        time_in_dt = datetime.fromisoformat(time_in.replace("T", " "))
        time_out_dt = datetime.fromisoformat(time_out.replace("T", " ")) if time_out else None

        if time_out_dt and time_out_dt < time_in_dt:
            raise ValueError("????? ????? ?? ????? ???? ?????? ??????? ???????")

        record.employee_id = employee_id
        record.time_in = time_in_dt
        record.time_out = time_out_dt
        db.commit()
        return RedirectResponse(url="/", status_code=303)
    except Exception as e:
        db.rollback()
        employees = db.query(Employee).order_by(Employee.id).all()
        return HTMLResponse(
            content=_build_attendance_form_html(employees=employees, record=record, error=f"?????? ??????????: {str(e)}"),
            status_code=400,
        )


@router.post("/attendance/delete/{record_id}")
def delete_attendance(record_id: int, db: Session = Depends(get_db)):
    record = db.query(AttendanceRecord).filter(AttendanceRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="?????? ????????? ?? ???????")

    db.delete(record)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.get("/api/records")
def get_records_api(db: Session = Depends(get_db)):
    """API-эндпоинт для получения данных в JSON формате"""
    records = db.query(AttendanceRecord).order_by(AttendanceRecord.time_in.desc()).all()
    return records

def _resolve_calendar_base_url(base_url: Optional[str] = None) -> str:
    raw = (base_url or CALENDAR_API_BASE or "").rstrip("/")
    if not raw:
        return ""
    if raw.endswith("/api/calendar"):
        return raw
    return f"{raw}/api/calendar"


def _fetch_calendar_json(path: str, base_url: Optional[str] = None) -> Dict:
    api_base = _resolve_calendar_base_url(base_url)
    if not api_base:
        print("Calendar API base URL is empty; skipping calendar request")
        return {}

    url = f"{api_base}/{path.lstrip('/')}"
    try:
        headers = {"User-Agent": "AttendanceSystem/1.0"}
        response = requests.get(url, timeout=5, headers=headers)
        if response.status_code != 200:
            print(f"Calendar API request failed: {url} -> HTTP {response.status_code}")
            return {}

        data = response.json()
        return data if isinstance(data, dict) else {"items": data}
    except requests.exceptions.SSLError as ssl_error:
        # Fallback for environments with broken local CA chain.
        try:
            print(f"Calendar API SSL error for {url}: {ssl_error}; retrying without certificate verification")
            headers = {"User-Agent": "AttendanceSystem/1.0"}
            response = requests.get(url, timeout=5, headers=headers, verify=False)
            if response.status_code != 200:
                print(f"Calendar API request failed after SSL retry: {url} -> HTTP {response.status_code}")
                return {}
            data = response.json()
            return data if isinstance(data, dict) else {"items": data}
        except Exception as retry_error:
            print(f"Calendar API retry failed for {url}: {retry_error}")
            return {}
    except Exception:
        print(f"Calendar API request error for {url}")
        return {}


def _normalize_date(value, year: int, month: Optional[int] = None) -> Optional[date]:
    if value is None:
        return None

    if isinstance(value, date):
        if value.year == year and (month is None or value.month == month):
            return value
        return None

    if isinstance(value, int):
        if month is None:
            return None
        try:
            parsed = date(year, month, value)
            if month is None or parsed.month == month:
                return parsed
        except Exception:
            return None

    if isinstance(value, str):
        value = value.strip()
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d"):
            try:
                parsed = datetime.strptime(value, fmt).date()
                if parsed.year == year and (month is None or parsed.month == month):
                    return parsed
            except ValueError:
                continue

        if value.isdigit() and month is not None:
            try:
                parsed = date(year, month, int(value))
                return parsed
            except Exception:
                return None

    return None


def get_work_calendar(year: int, month: int, base_url: Optional[str] = None) -> Dict:
    data = _fetch_calendar_json(f"{year}/{month}", base_url=base_url)
    if not data:
        return {}

    month_data = data.get("month", data)
    if not isinstance(month_data, dict):
        return {}

    working_days = month_data.get("workingDays")
    working_hours = month_data.get("workingHours")
    short_days = month_data.get("shortDays", 0)

    if working_days is None or working_hours is None:
        return {}

    try:
        return {
            "working_days": int(working_days),
            "working_hours": float(working_hours),
            "short_days": int(short_days),
        }
    except (TypeError, ValueError):
        return {}


def get_holidays_and_short_days(
    year: int,
    month: Optional[int] = None,
    base_url: Optional[str] = None,
) -> Tuple[Set[date], Set[date]]:
    data = _fetch_calendar_json(f"{year}/holidays", base_url=base_url)
    if not data:
        return set(), set()

    holiday_dates: Set[date] = set()
    short_dates: Set[date] = set()

    def _status_text(item: Dict) -> str:
        return " ".join(
            str(item.get(k, "")).lower()
            for k in ("type", "status", "name", "title", "kind")
        )

    def _parse_item_date(item: Dict) -> Optional[date]:
        raw_date = item.get("date") or item.get("day")
        parsed = _normalize_date(raw_date, year, month)
        if parsed:
            return parsed

        month_value = item.get("month") or item.get("month_number")
        day_value = item.get("day") or item.get("day_of_month") or item.get("d")
        if month_value is not None and day_value is not None:
            try:
                m = int(month_value)
                d = int(day_value)
                parsed = date(year, m, d)
                if month is None or parsed.month == month:
                    return parsed
            except Exception:
                return None
        return None

    def _collect_dates(values, target: Set[date]):
        if isinstance(values, dict):
            # Example: {"3": [8,9], "5": [1]}
            for m_key, days in values.items():
                try:
                    m = int(str(m_key))
                except Exception:
                    continue
                if month is not None and m != month:
                    continue
                if isinstance(days, list):
                    for d in days:
                        parsed = _normalize_date(d, year, m)
                        if parsed:
                            target.add(parsed)
            return

        if isinstance(values, list):
            for raw in values:
                if isinstance(raw, dict):
                    # Example month bundle:
                    # {"month": 3, "holidays": [8,9], "short_days": [7]}
                    bundle_month = raw.get("month") or raw.get("month_number")
                    if bundle_month is not None:
                        try:
                            bm = int(bundle_month)
                        except Exception:
                            bm = None
                        if bm is not None and (month is None or bm == month):
                            nested = raw.get("holidays")
                            if nested is None:
                                nested = raw.get("days")
                            if isinstance(nested, list):
                                for d in nested:
                                    parsed = _normalize_date(d, year, bm)
                                    if parsed:
                                        target.add(parsed)
                            nested_short = raw.get("short_days") or raw.get("shortened_days")
                            if isinstance(nested_short, list):
                                for d in nested_short:
                                    parsed = _normalize_date(d, year, bm)
                                    if parsed:
                                        short_dates.add(parsed)

                    parsed = _parse_item_date(raw)
                else:
                    parsed = _normalize_date(raw, year, month)
                if parsed:
                    target.add(parsed)
            return

    # Preferred contract: {holidays: [...], short_days: [...]}
    _collect_dates(data.get("holidays", []), holiday_dates)

    short_sources = []
    short_sources.extend(data.get("short_days", []))
    short_sources.extend(data.get("shortened_days", []))
    _collect_dates(short_sources, short_dates)

    # Fallback contract: list of day objects in "items" or "days"
    day_items = []
    if isinstance(data.get("items"), list):
        day_items.extend(data["items"])
    if isinstance(data.get("days"), list):
        day_items.extend(data["days"])

    for item in day_items:
        if not isinstance(item, dict):
            continue

        parsed = _parse_item_date(item)
        if not parsed:
            continue

        status = _status_text(item)
        is_working_day = item.get("is_working_day")
        if is_working_day is None:
            is_working_day = item.get("isWorkingDay")
        if is_working_day is None:
            is_working_day = item.get("working")

        is_holiday = bool(item.get("is_holiday") or item.get("holiday"))
        is_short = bool(item.get("is_short") or item.get("short"))

        holiday_tokens = ("holiday", "weekend", "non-working", "nonworking", "public")
        short_tokens = ("short", "shortened", "preholiday")

        if (
            is_holiday
            or is_working_day is False
            or any(token in status for token in holiday_tokens)
        ):
            holiday_dates.add(parsed)
        if is_short or any(token in status for token in short_tokens):
            short_dates.add(parsed)

    return holiday_dates, short_dates


def get_calendar_day_info(
    target_date: date,
    base_url: Optional[str] = None,
) -> Dict:
    data = _fetch_calendar_json(
        f"{target_date.year}/{target_date.month:02d}/{target_date.day:02d}",
        base_url=base_url,
    )
    if not data:
        return {}

    is_working_day = data.get("isWorkingDay")
    if is_working_day is None:
        is_working_day = data.get("is_working_day")

    is_short_day = data.get("isShortDay")
    if is_short_day is None:
        is_short_day = data.get("is_short_day")

    holiday_name = data.get("holiday") or data.get("holidayName") or ""

    return {
        "is_working_day": None if is_working_day is None else bool(is_working_day),
        "is_short_day": bool(is_short_day),
        "holiday_name": str(holiday_name) if holiday_name else "",
    }


def calculate_work_hours(
    year: int,
    month: int,
    base_url: Optional[str] = None,
) -> Tuple[int, int]:
    calendar_data = get_work_calendar(year, month, base_url=base_url)

    if calendar_data:
        work_days = calendar_data.get("working_days", 0)
        work_hours = calendar_data.get("working_hours", 0)
        work_minutes = int(float(work_hours) * 60)
        return work_days, work_minutes

    holiday_dates, short_dates = get_holidays_and_short_days(
        year,
        month,
        base_url=base_url,
    )
    return calculate_work_days_fallback(
        year,
        month,
        holiday_dates=holiday_dates,
        short_dates=short_dates,
    )


def calculate_work_days_fallback(
    year: int,
    month: int,
    holiday_dates: Optional[Set[date]] = None,
    short_dates: Optional[Set[date]] = None,
) -> Tuple[int, int]:
    from calendar import monthrange

    holidays = holiday_dates or set()
    short_days = short_dates or set()

    _, days_in_month = monthrange(year, month)

    work_days = 0
    total_minutes = 0

    for day in range(1, days_in_month + 1):
        current_date = date(year, month, day)
        weekday = current_date.weekday()

        if weekday >= 5:
            continue
        if current_date in holidays:
            continue

        work_days += 1

        if weekday == 4:
            day_minutes = 420
        else:
            day_minutes = 495

        if current_date in short_days:
            day_minutes = max(day_minutes - 60, 0)

        total_minutes += day_minutes

    return work_days, total_minutes


def format_hours_minutes(total_minutes: int) -> str:
    """Форматирует минуты в часы и минуты"""
    hours = total_minutes // 60
    minutes = total_minutes % 60
    return f"{hours} ч {minutes} мин"

@router.get("/attendance/summary", response_class=HTMLResponse)
def attendance_summary(
    request: Request,
    db: Session = Depends(get_db),
    year: Optional[int] = Query(None, description="Год"),
    month: Optional[int] = Query(None, description="Месяц (1-12)")
):
    """Отображает суммарное рабочее время всех сотрудников за выбранный месяц"""
    
    today = datetime.now()
    
    # Получаем все доступные годы из таблицы посещаемости
    year_query = db.query(
        func.extract('year', AttendanceRecord.time_in).label('year')
    ).distinct().order_by('year').all()
    
    available_years = [int(y[0]) for y in year_query if y[0] is not None]
    
    # Если нет данных в таблице, используем текущий год
    if not available_years:
        available_years = [today.year]
    
    min_year = min(available_years)
    max_year = max(available_years)
    
    # Если год не указан или указан несуществующий, используем текущий год из доступных
    if year is None or year not in available_years:
        if today.year in available_years:
            year = today.year
        else:
            year = max_year
    
    # Получаем все доступные месяцы для выбранного года
    month_query = db.query(
        func.extract('month', AttendanceRecord.time_in).label('month')
    ).filter(
        func.extract('year', AttendanceRecord.time_in) == year
    ).distinct().order_by('month').all()
    
    available_months = [int(m[0]) for m in month_query if m[0] is not None]
    
    # Если месяц не указан или указан несуществующий
    if month is None or month not in available_months:
        if available_months:
            month = max(available_months)
        else:
            month = today.month
    
    # Определяем начало и конец выбранного месяца
    try:
        date_from_dt = datetime(year, month, 1, 0, 0, 0)
        
        # Последний день месяца
        if month == 12:
            date_to_dt = datetime(year + 1, 1, 1, 0, 0, 0) - timedelta(seconds=1)
        else:
            date_to_dt = datetime(year, month + 1, 1, 0, 0, 0) - timedelta(seconds=1)
    except:
        if available_months:
            month = min(available_months)
        else:
            month = 1
        date_from_dt = datetime(year, month, 1, 0, 0, 0)
        if month == 12:
            date_to_dt = datetime(year + 1, 1, 1, 0, 0, 0) - timedelta(seconds=1)
        else:
            date_to_dt = datetime(year, month + 1, 1, 0, 0, 0) - timedelta(seconds=1)
    
    # Получаем данные производственного календаря
    # IMPORTANT:
    # Use explicit calendar service base URL from CALENDAR_API_BASE.
    # Do not auto-point to this app base URL, because this app may not expose
    # /api/calendar routes and would return 404.
    work_days_count, total_work_minutes = calculate_work_hours(year, month)
    
    # Базовый запрос
    query = db.query(AttendanceRecord).join(Employee)
    
    # Применяем фильтры по дате
    query = query.filter(AttendanceRecord.time_in >= date_from_dt)
    query = query.filter(AttendanceRecord.time_in <= date_to_dt)
    
    # Получаем все записи за период
    records = query.all()
    
    # Получаем всех сотрудников (сортировка по ID)
    employees = db.query(Employee).order_by(Employee.id).all()
    
    # Рассчитываем статистику
    total_seconds = 0
    employee_stats = {}
    
    # Инициализируем статистику для всех сотрудников (даже с нулями)
    for emp in employees:
        employee_stats[emp.id] = {
            'name': get_full_name(emp),
            'seconds': 0,
            'days': set(),
            'records': 0
        }
    
    # Собираем статистику по записям
    for record in records:
        if record.time_out and record.time_in:
            # Используем функцию с вычетом обеда
            hours, minutes, lunch_minutes, weekday = calculate_work_duration(record.time_in, record.time_out)
            if hours is not None:
                seconds = hours * 3600 + minutes * 60
                total_seconds += seconds
                
                emp_id = record.employee_id
                if emp_id in employee_stats:
                    employee_stats[emp_id]['seconds'] += seconds
                    employee_stats[emp_id]['days'].add(record.time_in.date())
                    employee_stats[emp_id]['records'] += 1
    
    # Конвертируем секунды в часы и минуты
    total_hours = int(total_seconds // 3600)
    total_minutes = int((total_seconds % 3600) // 60)
    
    # Рассчитываем процент выполнения плана
    if total_work_minutes > 0:
        completion_percentage = (total_seconds / 60 / total_work_minutes * 100)
    else:
        completion_percentage = 0
    
    # Названия месяцев для отображения
    month_names = {
        1: 'Январь', 2: 'Февраль', 3: 'Март', 4: 'Апрель', 5: 'Май', 6: 'Июнь',
        7: 'Июль', 8: 'Август', 9: 'Сентябрь', 10: 'Октябрь', 11: 'Ноябрь', 12: 'Декабрь'
    }
    
    # Генерируем опции для выпадающего списка годов
    year_options = []
    for y in sorted(available_years):
        selected = "selected" if y == year else ""
        year_options.append(f'<option value="{y}" {selected}>{y}</option>')
    
    # Генерируем опции для выпадающего списка месяцев
    month_options = []
    for m in range(1, 13):
        if m in available_months:
            selected = "selected" if m == month else ""
            month_options.append(f'<option value="{m}" {selected}>{month_names[m]}</option>')
        else:
            month_options.append(f'<option value="{m}" disabled style="color: #999;">{month_names[m]} (нет данных)</option>')
    
    # Формируем HTML
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Суммарное рабочее время</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            * {{
                box-sizing: border-box;
                margin: 0;
                padding: 0;
            }}
            
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                line-height: 1.6;
                color: #333;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
                padding: 20px;
            }}
            
            .container {{
                max-width: 1200px;
                margin: 0 auto;
                background: white;
                border-radius: 15px;
                overflow: hidden;
                box-shadow: 0 20px 40px rgba(0,0,0,0.1);
            }}
            
            .header {{
                background: linear-gradient(135deg, #FF9800 0%, #F57C00 100%);
                color: white;
                padding: 30px;
                text-align: center;
            }}
            
            .header h1 {{
                font-size: 2.5rem;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 15px;
            }}
            
            .header-top {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 15px;
                flex-wrap: wrap;
                gap: 20px;
            }}
            
            .nav-tabs {{
                display: flex;
                background: rgba(255,255,255,0.1);
                border-radius: 10px;
                overflow: hidden;
            }}
            
            .nav-tab {{
                padding: 12px 25px;
                color: white;
                text-decoration: none;
                font-weight: 500;
                transition: background 0.3s;
                display: flex;
                align-items: center;
                gap: 8px;
                height: 48px;
                line-height: 1;
                white-space: nowrap;
            }}
            
            .nav-tab:hover {{
                background: rgba(255,255,255,0.2);
            }}
            
            .nav-tab.active {{
                background: rgba(255,255,255,0.3);
                font-weight: 600;
            }}
            
            .summary-card {{
                background: linear-gradient(135deg, #FF9800 0%, #F57C00 100%);
                color: white;
                padding: 30px;
                margin: 20px;
                border-radius: 15px;
                box-shadow: 0 10px 30px rgba(255, 152, 0, 0.3);
                text-align: center;
            }}
            
            .summary-card h2 {{
                font-size: 2rem;
                margin-bottom: 10px;
            }}
            
            .summary-card .time {{
                font-size: 4rem;
                font-weight: bold;
                margin: 20px 0;
            }}
            
            .summary-card .period {{
                font-size: 3rem;
                opacity: 0.9;
            }}
            
            .stats-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                gap: 20px;
                padding: 20px;
            }}
            
            .stat-box {{
                background: #f8f9fa;
                padding: 25px;
                border-radius: 12px;
                text-align: center;
                box-shadow: 0 4px 6px rgba(0,0,0,0.05);
            }}
            
            .stat-box i {{
                font-size: 2.5rem;
                color: #FF9800;
                margin-bottom: 10px;
            }}
            
            .stat-box .value {{
                font-size: 2rem;
                font-weight: bold;
                color: #333;
            }}
            
            .stat-box .label {{
                color: #6c757d;
                margin-top: 5px;
            }}
            
            .stat-box .sub-value {{
                font-size: 0.9rem;
                color: #6c757d;
                margin-top: 5px;
            }}
            
            .stat-box .plan-value {{
                font-size: 1.2rem;
                color: #FF9800;
                font-weight: bold;
                margin-top: 10px;
            }}
            
            .progress-container {{
                margin-top: 15px;
                width: 100%;
            }}
            
            .progress-bar-bg {{
                width: 100%;
                height: 10px;
                background: #e9ecef;
                border-radius: 5px;
                overflow: hidden;
            }}
            
            .progress-bar-fill {{
                height: 100%;
                background: #FF9800;
                border-radius: 5px;
                transition: width 0.3s ease;
            }}
            
            .filters-section {{
                background: white;
                padding: 20px;
                border-bottom: 1px solid #dee2e6;
            }}
            
            .filters-form {{
                display: flex;
                flex-wrap: wrap;
                gap: 15px;
                align-items: flex-end;
            }}
            
            .filter-group {{
                flex: 1 1 150px;
            }}
            
            .filter-group label {{
                display: block;
                margin-bottom: 5px;
                font-size: 0.9rem;
                color: #6c757d;
                font-weight: 600;
            }}
            
            .filter-control {{
                width: 100%;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 0.95rem;
                height: 42px;
            }}
            
            .filter-control:focus {{
                border-color: #FF9800;
                outline: none;
                box-shadow: 0 0 0 3px rgba(255, 152, 0, 0.1);
            }}
            
            .btn {{
                padding: 12px 24px;
                border: none;
                border-radius: 8px;
                cursor: pointer;
                font-size: 1rem;
                font-weight: 600;
                transition: all 0.3s ease;
                text-decoration: none;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                height: 48px;
                line-height: 1;
                white-space: nowrap;
            }}
            
            .btn-primary {{
                background: #FF9800;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #F57C00;
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(255, 152, 0, 0.3);
            }}
            
            .btn-secondary {{
                background: #6c757d;
                color: white;
            }}
            
            .btn-secondary:hover {{
                background: #5a6268;
            }}
            
            .employee-table {{
                padding: 20px;
            }}
            
            table {{
                width: 100%;
                border-collapse: collapse;
            }}
            
            th {{
                background: #fff3e0;
                color: #F57C00;
                font-weight: 600;
                padding: 16px;
                text-align: left;
                border-bottom: 2px solid #FFE0B2;
            }}
            
            td {{
                padding: 14px 16px;
                border-bottom: 1px solid #e9ecef;
            }}
            
            tr:hover {{
                background-color: #fff8f0;
            }}
            
            .progress-bar {{
                width: 100%;
                height: 8px;
                background: #e9ecef;
                border-radius: 4px;
                overflow: hidden;
                margin-top: 5px;
            }}
            
            .progress-fill {{
                height: 100%;
                background: #FF9800;
                border-radius: 4px;
            }}
            
            .footer {{
                text-align: center;
                padding: 20px;
                color: #6c757d;
                background: #f8f9fa;
                border-top: 1px solid #dee2e6;
            }}
            
            .no-data-message {{
                text-align: center;
                padding: 30px;
                background: #fff3cd;
                border: 1px solid #ffeeba;
                color: #856404;
                border-radius: 8px;
                margin: 20px;
            }}
            
            .api-status {{
                font-size: 0.8rem;
                color: #6c757d;
                margin-top: 5px;
            }}
            
            .api-status.working {{
                color: #4CAF50;
            }}
            
            .api-status.error {{
                color: #f44336;
            }}
            
            @media (max-width: 768px) {{
                .header h1 {{
                    font-size: 1.8rem;
                }}
                
                .summary-card .time {{
                    font-size: 2.5rem;
                }}
                
                .filters-form {{
                    flex-direction: column;
                }}
                
                .filter-group {{
                    width: 100%;
                }}
                
                .btn {{
                    height: 44px;
                    padding: 10px 16px;
                }}
            }}

            @media print {{
                @page {{
                    size: A4 landscape;
                    margin: 8mm;
                }}

                body {{
                    background: #fff !important;
                    margin: 0 !important;
                    padding: 0 !important;
                }}

                body * {{
                    visibility: hidden !important;
                }}

                .employee-table,
                .employee-table * {{
                    visibility: visible !important;
                }}

                .employee-table {{
                    position: absolute !important;
                    left: 0 !important;
                    top: 0 !important;
                    width: 100% !important;
                    margin: 0 !important;
                    padding: 0 !important;
                    border: none !important;
                    box-shadow: none !important;
                    transform: scale(1) !important;
                    transform-origin: top left !important;
                }}

                table {{
                    width: 100% !important;
                    border-collapse: collapse !important;
                    table-layout: fixed !important;
                    font-size: 11.5px !important;
                }}

                th, td {{
                    padding: 4px 6px !important;
                    line-height: 1.15 !important;
                }}

                .progress-bar,
                .employee-table i {{
                    display: none !important;
                }}

                td, th {{
                    white-space: nowrap !important;
                }}
            }}
        </style>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-top">
                    <h1><i class="fas fa-chart-pie"></i> Суммарное рабочее время</h1>
                    <div class="nav-tabs">
                        <a href="/" class="nav-tab">
                            <i class="fas fa-clipboard-list"></i> Посещаемость
                        </a>
                        <a href="/attendance/summary" class="nav-tab active">
                            <i class="fas fa-chart-pie"></i> Общее время
                        </a>
                        <a href="/employees" class="nav-tab">
                            <i class="fas fa-users"></i> Сотрудники
                        </a>
                        <a href="/devices" class="nav-tab">
                            <i class="fas fa-network-wired"></i> Устройства
                        </a>
                        <a href="/sync" class="nav-tab">
    <i class="fas fa-sync-alt"></i> Синхронизация
</a>
                    </div>
                </div>
            </div>
            
            <div class="filters-section">
                <form method="get" action="/attendance/summary" class="filters-form">
                    <div class="filter-group">
                        <label><i class="fas fa-calendar"></i> Год</label>
                        <select name="year" class="filter-control" onchange="this.form.submit()">
                            {''.join(year_options)}
                        </select>
                    </div>
                    
                    <div class="filter-group">
                        <label><i class="fas fa-calendar-alt"></i> Месяц</label>
                        <select name="month" class="filter-control">
                            {''.join(month_options)}
                        </select>
                    </div>
                    
                    <div class="filter-actions">
                        <button type="submit" class="btn btn-primary">
                            <i class="fas fa-calculator"></i> Показать
                        </button>
                        <a href="/attendance/summary" class="btn btn-secondary">
                            <i class="fas fa-times"></i> Сбросить
                        </a>
                        <button type="button" class="btn btn-secondary no-print" onclick="window.print()">
                            <i class="fas fa-print"></i> Печать
                        </button>
                    </div>
                </form>
            </div>
    """
    
    # Проверяем, есть ли записи за выбранный период
    if not records:
        html_content += f"""
            <div class="no-data-message">
                <i class="fas fa-info-circle"></i> Нет данных о посещаемости за {month_names[month]} {year} года
            </div>
        """
    
    html_content += f"""
            <div class="summary-card">
                <h2><i class="fas fa-clock"></i> Общее рабочее время за</h2>
                <div class="period">
                    <i class="fas fa-calendar-alt"></i> {month_names[month]} {year}
                </div>
            </div>
            
            <div class="stats-grid">
                <div class="stat-box">
                    <i class="fas fa-users"></i>
                    <div class="value">{len(employee_stats)}</div>
                    <div class="label">Сотрудников</div>
                </div>
                <div class="stat-box">
                    <i class="fas fa-briefcase"></i>
                    <div class="value">{work_days_count}</div>
                    <div class="label">Кол-во рабочих дней</div>
                    <div class="sub-value">в месяце</div>
                </div>
                <div class="stat-box">
                    <i class="fas fa-hourglass-half"></i>
                    <div class="value">{format_hours_minutes(total_work_minutes)}</div>
                    <div class="label">Кол-во рабочих часов</div>
                    <div class="sub-value">в месяце</div>
                </div>
            </div>
            
            <div class="employee-table">
                <h3 style="margin-bottom: 20px; color: #F57C00;">
                    <i class="fas fa-user-clock"></i> Детализация по сотрудникам
                </h3>
                <table>
                    <thead>
                        <tr>
                            <th><i class="fas fa-id-card"></i> ID</th>
                            <th><i class="fas fa-user"></i> Сотрудник</th>
                            <th><i class="fas fa-clock"></i> Отработано часов</th>
                            <th><i class="fas fa-calendar-day"></i> Расчетное кол-во дней</th>
                            <th><i class="fas fa-chart-bar"></i> В среднем в день</th>
                            <th><i class="fas fa-tasks"></i> % от плана</th>
                        </tr>
                    </thead>
                    <tbody>
    """
    
    # Сортируем сотрудников по ID
    sorted_employees = sorted(employee_stats.items(), key=lambda x: x[0])
    
    for emp_id, stats in sorted_employees:
        hours = int(stats['seconds'] // 3600)
        minutes = int((stats['seconds'] % 3600) // 60)
        
        # Расчетное количество дней (отработанные часы делить на 8)
        calculated_days = round(stats['seconds'] / 3600 / 8, 1)
        
        # Среднее количество часов в день (отработанные часы / количество рабочих дней в месяце)
        avg_hours_per_day = round(stats['seconds'] / 3600 / work_days_count, 1) if work_days_count > 0 else 0
        
        # Процент от плана для сотрудника
        if total_work_minutes > 0:
            employee_plan_percentage = (stats['seconds'] / 60 / total_work_minutes * 100)
        else:
            employee_plan_percentage = 0
        
        html_content += f"""
                        <tr>
                            <td><strong>#{emp_id}</strong></td>
                            <td><i class="fas fa-user-circle"></i> <strong>{stats['name']}</strong></td>
                            <td>
                                <span style="font-weight: bold;">{hours} ч {minutes} мин</span>
                            </td>
                            <td>{calculated_days}</td>
                            <td>{avg_hours_per_day} ч</td>
                            <td>
                                <span style="font-weight: bold;">
                                    {employee_plan_percentage:.1f}%
                                </span>
                                <div class="progress-bar">
                                    <div class="progress-fill" style="width: {min(employee_plan_percentage, 100)}%;"></div>
                                </div>
                            </td>
                        </tr>
        """
    
    if not employee_stats:
        html_content += """
                        <tr>
                            <td colspan="6" style="text-align: center; padding: 40px; color: #6c757d;">
                                <i class="fas fa-info-circle"></i> Нет данных за выбранный месяц
                            </td>
                        </tr>
        """
    
    html_content += f"""
                    </tbody>
                </table>
            </div>
            
            <div class="footer">
                <p>© 2026 Система учета посещаемости • Суммарное рабочее время</p>
                <p class="api-status {'' if total_work_minutes > 0 else 'error'}">
                    <i class="fas fa-cloud"></i> Данные производственного календаря: {'загружены' if total_work_minutes > 0 else 'недоступны (используется расчётный метод)'}
                </p>
            </div>
        </div>
    </body>
    </html>
    """
    
    return HTMLResponse(content=html_content)

@router.get("/health")
def health_check():
    """Проверка состояния сервиса"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "database": DATABASE_URL
    }
