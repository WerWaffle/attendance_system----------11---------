from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from database_models import Card, Employee
from dependencies import get_db

router = APIRouter()

def get_full_name(employee):
    """Возвращает полное имя сотрудника"""
    if not employee:
        return "Неизвестный сотрудник"
    
    parts = []
    if employee.last_name:
        parts.append(employee.last_name)
    if employee.first_name:
        parts.append(employee.first_name)
    if employee.middle_name:
        parts.append(employee.middle_name)
    
    return " ".join(parts) if parts else f"Сотрудник #{employee.id}"

@router.get("/employees", response_class=HTMLResponse)
def employees_page(
    request: Request,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    search: Optional[str] = None
):
    """Страница управления сотрудниками"""
    
    # Базовый запрос
    query = db.query(Employee)
    
    # Поиск по имени/фамилии
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (Employee.first_name.ilike(search_term)) |
            (Employee.last_name.ilike(search_term)) |
            (Employee.middle_name.ilike(search_term))
        )
    
    # Пагинация
    per_page = 20
    total_records = query.count()
    total_pages = (total_records + per_page - 1) // per_page
    offset = (page - 1) * per_page
    
    employees = query.order_by(Employee.id)\
                     .offset(offset).limit(per_page).all()
    
    # Получаем количество карт для каждого сотрудника
    employees_with_stats = []
    for emp in employees:
        active_cards = sum(1 for card in emp.cards if card.is_active)
        total_cards = len(emp.cards)
        employees_with_stats.append({
            "employee": emp,
            "active_cards": active_cards,
            "total_cards": total_cards
        })
    
    html_content = generate_employees_html(
        employees_with_stats=employees_with_stats,
        page=page,
        total_pages=total_pages,
        total_records=total_records,
        search=search,
        current_time=datetime.now()
    )
    
    return HTMLResponse(content=html_content)

@router.get("/employees/add", response_class=HTMLResponse)
def add_employee_page(request: Request):
    """Страница добавления нового сотрудника"""
    html_content = generate_employee_form_html(mode="add")
    return HTMLResponse(content=html_content)

@router.get("/employees/edit/{employee_id}", response_class=HTMLResponse)
def edit_employee_page(request: Request, employee_id: int, db: Session = Depends(get_db)):
    """Страница редактирования сотрудника"""
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    
    html_content = generate_employee_form_html(mode="edit", employee=employee)
    return HTMLResponse(content=html_content)

@router.post("/employees/save")
def save_employee(
    request: Request,
    db: Session = Depends(get_db),
    employee_id: Optional[int] = Form(None),
    first_name: str = Form(...),
    last_name: str = Form(...),
    middle_name: Optional[str] = Form(None),
    is_active: bool = Form(True)
):
    """Сохранение сотрудника (создание или обновление)"""
    try:
        if employee_id:
            # Редактирование существующего
            employee = db.query(Employee).filter(Employee.id == employee_id).first()
            if not employee:
                raise HTTPException(status_code=404, detail="Сотрудник не найден")
            
            employee.first_name = first_name
            employee.last_name = last_name
            employee.middle_name = middle_name
            employee.is_active = is_active
            
            message = "Сотрудник успешно обновлен"
        else:
            # Создание нового
            employee = Employee(
                first_name=first_name,
                last_name=last_name,
                middle_name=middle_name,
                is_active=is_active
            )
            db.add(employee)
            message = "Сотрудник успешно добавлен"
        
        db.commit()
        
        # Перенаправляем на страницу сотрудников
        return RedirectResponse(url="/employees", status_code=303)
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка сохранения: {str(e)}")

@router.post("/employees/delete/{employee_id}")
def delete_employee(employee_id: int, db: Session = Depends(get_db)):
    """Удаление сотрудника"""
    try:
        employee = db.query(Employee).filter(Employee.id == employee_id).first()
        if not employee:
            raise HTTPException(status_code=404, detail="Сотрудник не найден")
        
        # Удаляем сотрудника (карты удалятся каскадно)
        db.delete(employee)
        db.commit()
        
        return {"status": "success", "message": "Сотрудник удален"}
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка удаления: {str(e)}")

@router.get("/employees/{employee_id}/cards", response_class=HTMLResponse)
def employee_cards_page(request: Request, employee_id: int, db: Session = Depends(get_db)):
    """Страница управления картами сотрудника"""
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Сотрудник не найден")
    
    html_content = generate_employee_cards_html(employee)
    return HTMLResponse(content=html_content)

@router.post("/employees/{employee_id}/cards/add")
def add_card_to_employee(
    employee_id: int,
    card_number: str = Form(...),
    db: Session = Depends(get_db)
):
    """Добавление карты сотруднику"""
    try:
        # Проверяем уникальность карты
        existing_card = db.query(Card).filter(Card.card_number == card_number).first()
        if existing_card:
            raise HTTPException(status_code=400, detail="Карта с таким номером уже существует")
        
        # Создаем новую карту
        card = Card(
            card_number=card_number,
            employee_id=employee_id,
            is_active=True
        )
        
        db.add(card)
        db.commit()
        
        return RedirectResponse(url=f"/employees/{employee_id}/cards", status_code=303)
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка добавления карты: {str(e)}")

@router.post("/employees/cards/{card_id}/toggle")
def toggle_card_status(card_id: int, db: Session = Depends(get_db)):
    """Активация/деактивация карты"""
    try:
        card = db.query(Card).filter(Card.id == card_id).first()
        if not card:
            raise HTTPException(status_code=404, detail="Карта не найдена")
        
        card.is_active = not card.is_active
        db.commit()
        
        return {"status": "success", "is_active": card.is_active}
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка: {str(e)}")

@router.post("/employees/cards/{card_id}/delete")
def delete_card(card_id: int, db: Session = Depends(get_db)):
    """Удаление карты"""
    try:
        card = db.query(Card).filter(Card.id == card_id).first()
        if not card:
            raise HTTPException(status_code=404, detail="Карта не найдена")
        
        employee_id = card.employee_id
        db.delete(card)
        db.commit()
        
        return RedirectResponse(url=f"/employees/{employee_id}/cards", status_code=303)
        
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка удаления: {str(e)}")

def generate_employees_html(employees_with_stats, page, total_pages, total_records, search, current_time):
    """Генерация HTML для страницы сотрудников"""
    
    search_value = search or ""
    
    html = f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Управление сотрудниками</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <style>
            * {{
                margin: 0;
                padding: 0;
                box-sizing: border-box;
            }}
            
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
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
                background: linear-gradient(135deg, #2196F3 0%, #0d47a1 100%);
                color: white;
                padding: 33px;
                text-align: center;
            }}
            
            .header-top {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 20px;
                flex-wrap: wrap;
                gap: 20px;
            }}
            
            .header h1 {{
                font-size: 2.5rem;
                display: flex;
                align-items: center;
                justify-content: center;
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
            
            .controls-bar {{
                background: #f5f5f5;
                padding: 20px 30px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 15px;
                border-bottom: 1px solid #e0e0e0;
            }}
            
            .search-box {{
                display: flex;
                gap: 10px;
                flex: 1;
                max-width: 400px;
            }}
            
            .search-box input {{
                flex: 1;
                padding: 10px 15px;
                border: 2px solid #ddd;
                border-radius: 8px;
                font-size: 16px;
            }}
            
            .search-box button {{
                padding: 10px 20px;
                background: #2196F3;
                color: white;
                border: none;
                border-radius: 8px;
                cursor: pointer;
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            
            .btn {{
                padding: 10px 20px;
                border: none;
                border-radius: 8px;
                cursor: pointer;
                font-weight: 500;
                text-decoration: none;
                display: inline-flex;
                align-items: center;
                gap: 8px;
                transition: all 0.3s;
            }}
            
            .btn-primary {{
                background: #4CAF50;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #45a049;
                transform: translateY(-2px);
            }}
            
            .btn-secondary {{
                background: #2196F3;
                color: white;
            }}
            
            .btn-danger {{
                background: #f44336;
                color: white;
            }}
            
            .btn-sm {{
                padding: 6px 12px;
                font-size: 14px;
            }}
            
            .stats {{
                display: flex;
                gap: 20px;
                color: white;
            }}
            
            .stat-item {{
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            
            .table-container {{
                padding: 20px;
                overflow-x: auto;
            }}
            
            table {{
                width: 100%;
                border-collapse: collapse;
                min-width: 1000px;
            }}
            
            th {{
                background: #f8f9fa;
                padding: 15px;
                text-align: left;
                font-weight: 600;
                color: #495057;
                border-bottom: 2px solid #dee2e6;
                position: sticky;
                top: 0;
            }}
            
            td {{
                padding: 15px;
                border-bottom: 1px solid #e9ecef;
            }}
            
            tr:hover {{
                background-color: #f8f9fa;
            }}
            
            .employee-name {{
                font-weight: 500;
                color: #2196F3;
            }}
            
            .status-active {{
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 4px 12px;
                border-radius: 20px;
                font-size: 14px;
                font-weight: 500;
            }}
            
            .status-active.true {{
                background: #e8f5e9;
                color: #2e7d32;
            }}
            
            .status-active.false {{
                background: #ffebee;
                color: #c62828;
            }}
            
            .cards-badge {{
                display: inline-flex;
                align-items: center;
                gap: 5px;
                padding: 4px 10px;
                background: #e3f2fd;
                border-radius: 12px;
                font-size: 14px;
            }}
            
            .actions {{
                display: flex;
                gap: 8px;
            }}
            
            .pagination {{
                display: flex;
                justify-content: center;
                align-items: center;
                gap: 10px;
                margin-top: 30px;
                padding: 20px;
            }}
            
            .page-link {{
                padding: 8px 15px;
                border: 1px solid #ddd;
                border-radius: 6px;
                text-decoration: none;
                color: #2196F3;
            }}
            
            .page-link.active {{
                background: #2196F3;
                color: white;
                border-color: #2196F3;
            }}
            
            .page-link:hover:not(.active) {{
                background: #f5f5f5;
            }}
            
            .no-data {{
                text-align: center;
                padding: 60px 20px;
                color: #666;
            }}
            
            .no-data h3 {{
                font-size: 1.5rem;
                margin-bottom: 15px;
                color: #495057;
            }}
            
            @media (max-width: 768px) {{
                .header-top {{
                    flex-direction: column;
                    gap: 15px;
                    text-align: center;
                }}
                
                .controls-bar {{
                    flex-direction: column;
                    align-items: stretch;
                }}
                
                .search-box {{
                    max-width: 100%;
                }}
                
                .stats {{
                    flex-direction: column;
                    gap: 10px;
                }}
                
                .actions {{
                    flex-wrap: wrap;
                }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-top">
                    <h1><i class="fas fa-users"></i> Управление сотрудниками</h1>
                    <div class="nav-tabs">
                        <a href="/" class="nav-tab">
                            <i class="fas fa-clipboard-list"></i> Посещаемость
                        </a>
                        <a href="/attendance/summary" class="nav-tab">
                            <i class="fas fa-chart-pie"></i> Общее время
                        </a>
                        <a href="/employees" class="nav-tab active">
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
            
            <div class="controls-bar">
                <form method="get" action="/employees" class="search-box">
                    <input type="text" name="search" value="{search_value}" 
                           placeholder="Поиск по имени или фамилии...">
                    <button type="submit">
                        <i class="fas fa-search"></i> Найти
                    </button>
                </form>
                
                <div>
                    <a href="/employees/add" class="btn btn-primary">
                        <i class="fas fa-plus"></i> Добавить сотрудника
                    </a>
                </div>
            </div>
            
            <div class="table-container">
    """
    
    if employees_with_stats:
        html += """
                <table>
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>ФИО</th>
                            <th>Карты</th>
                            <th>Статус</th>
                            <th>Действия</th>
                        </tr>
                    </thead>
                    <tbody>
        """
        
        for item in employees_with_stats:
            emp = item["employee"]
            full_name = f"{emp.last_name} {emp.first_name}"
            if emp.middle_name:
                full_name += f" {emp.middle_name}"
            
            html += f"""
                        <tr>
                            <td><strong>#{emp.id}</strong></td>
                            <td>
                                <div class="employee-name">{full_name}</div>
                                <div style="font-size: 14px; color: #666;">
                                    {emp.last_name} {emp.first_name[0]}. {emp.middle_name[0] + '. ' if emp.middle_name else ''}
                                </div>
                            </td>
                            <td>
                                <span class="cards-badge">
                                    <i class="fas fa-id-card"></i>
                                    {item['active_cards']}/{item['total_cards']} активны
                                </span>
                            </td>
                            <td>
                                <span class="status-active {str(emp.is_active).lower()}">
                                    <i class="fas fa-circle" style="font-size: 10px;"></i>
                                    {'Активен' if emp.is_active else 'Неактивен'}
                                </span>
                            </td>
                            <td>
                                <div class="actions">
                                    <a href="/employees/edit/{emp.id}" class="btn btn-secondary btn-sm">
                                        <i class="fas fa-edit"></i> Редактировать
                                    </a>
                                    <a href="/employees/{emp.id}/cards" class="btn btn-secondary btn-sm">
                                        <i class="fas fa-id-card"></i> Карты
                                    </a>
                                    <button onclick="confirmDelete({emp.id})" class="btn btn-danger btn-sm">
                                        <i class="fas fa-trash"></i> Удалить
                                    </button>
                                </div>
                            </td>
                        </tr>
            """
        
        html += """
                    </tbody>
                </table>
        """
    else:
        html += f"""
                <div class="no-data">
                    <h3><i class="fas fa-users-slash"></i> Сотрудники не найдены</h3>
                    <p>{"Попробуйте изменить условия поиска" if search else "Добавьте первого сотрудника"}</p>
                </div>
        """
    
    # Пагинация
    if total_pages > 1:
        html += """
                <div class="pagination">
        """
        
        # Кнопка "Назад"
        if page > 1:
            prev_url = f"/employees?page={page-1}"
            if search:
                prev_url += f"&search={search}"
            html += f'<a href="{prev_url}" class="page-link"><i class="fas fa-chevron-left"></i></a>'
        
        # Номера страниц
        for p in range(max(1, page-2), min(total_pages, page+2) + 1):
            page_url = f"/employees?page={p}"
            if search:
                page_url += f"&search={search}"
            active_class = "active" if p == page else ""
            html += f'<a href="{page_url}" class="page-link {active_class}">{p}</a>'
        
        # Кнопка "Вперед"
        if page < total_pages:
            next_url = f"/employees?page={page+1}"
            if search:
                next_url += f"&search={search}"
            html += f'<a href="{next_url}" class="page-link"><i class="fas fa-chevron-right"></i></a>'
        
        html += """
                </div>
        """
    
    html += f"""
            </div>
        </div>
        
        <script>
            function confirmDelete(employeeId) {{
                if (confirm('Вы уверены, что хотите удалить этого сотрудника? Все его карты также будут удалены.')) {{
                    fetch(`/employees/delete/${{employeeId}}`, {{
                        method: 'POST',
                        headers: {{
                            'Content-Type': 'application/json',
                        }},
                    }})
                    .then(response => response.json())
                    .then(data => {{
                        if (data.status === 'success') {{
                            alert('Сотрудник успешно удален');
                            window.location.reload();
                        }} else {{
                            alert('Ошибка при удалении: ' + data.detail);
                        }}
                    }})
                    .catch(error => {{
                        alert('Ошибка сети: ' + error);
                    }});
                }}
            }}
            
            // Автоматическое обновление каждые 60 секунд
            setTimeout(function() {{
                window.location.reload();
            }}, 60000);
        </script>
    </body>
    </html>
    """
    
    return html

def generate_employee_form_html(mode="add", employee=None):
    """Генерация HTML формы для добавления/редактирования сотрудника"""
    
    title = "Добавить сотрудника" if mode == "add" else "Редактировать сотрудника"
    action_url = "/employees/save"
    employee_id = employee.id if employee else ""
    first_name = employee.first_name if employee else ""
    last_name = employee.last_name if employee else ""
    middle_name = employee.middle_name if employee else ""
    is_active_checked = "checked" if not employee or employee.is_active else ""
    
    return f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{title}</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <style>
            * {{
                margin: 0;
                padding: 0;
                box-sizing: border-box;
            }}
            
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
                display: flex;
                align-items: center;
                justify-content: center;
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
                background: linear-gradient(135deg, #2196F3 0%, #0d47a1 100%);
                color: white;
                padding: 25px 30px;
            }}
            
            .header h1 {{
                font-size: 1.8rem;
                display: flex;
                align-items: center;
                gap: 15px;
            }}
            
            .content {{
                padding: 30px;
            }}
            
            .form-group {{
                margin-bottom: 25px;
            }}
            
            .form-group label {{
                display: block;
                margin-bottom: 8px;
                font-weight: 500;
                color: #333;
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            
            .form-group input[type="text"] {{
                width: 100%;
                padding: 12px 15px;
                border: 2px solid #ddd;
                border-radius: 8px;
                font-size: 16px;
                transition: border-color 0.3s;
            }}
            
            .form-group input[type="text"]:focus {{
                outline: none;
                border-color: #2196F3;
            }}
            
            .checkbox-group {{
                display: flex;
                align-items: center;
                gap: 10px;
            }}
            
            .checkbox-group input[type="checkbox"] {{
                width: 20px;
                height: 20px;
                cursor: pointer;
            }}
            
            .form-actions {{
                display: flex;
                gap: 15px;
                margin-top: 30px;
                padding-top: 20px;
                border-top: 1px solid #eee;
            }}
            
            .btn {{
                padding: 12px 25px;
                border: none;
                border-radius: 8px;
                font-size: 16px;
                font-weight: 500;
                cursor: pointer;
                text-decoration: none;
                display: inline-flex;
                align-items: center;
                gap: 8px;
                transition: all 0.3s;
            }}
            
            .btn-primary {{
                background: #4CAF50;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #45a049;
                transform: translateY(-2px);
            }}
            
            .btn-secondary {{
                background: #757575;
                color: white;
            }}
            
            .btn-secondary:hover {{
                background: #616161;
            }}
            
            .required::after {{
                content: " *";
                color: #f44336;
            }}
            
            .nav-tabs {{
                display: flex;
                margin-bottom: 20px;
                background: #f5f5f5;
                border-radius: 10px;
                overflow: hidden;
            }}
            
            .nav-tab {{
                flex: 1;
                padding: 12px;
                text-align: center;
                color: #666;
                text-decoration: none;
                font-weight: 500;
                transition: all 0.3s;
            }}
            
            .nav-tab:hover {{
                background: #e0e0e0;
            }}
            
            .nav-tab.active {{
                background: #2196F3;
                color: white;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1><i class="fas fa-user-edit"></i> {title}</h1>
            </div>
            
            <div class="content">
                <div class="nav-tabs">
                    <a href="/employees" class="nav-tab">
                        <i class="fas fa-arrow-left"></i> Назад к списку
                    </a>
                </div>
                
                <form method="post" action="{action_url}">
                    <input type="hidden" name="employee_id" value="{employee_id}">
                    
                    <div class="form-group">
                        <label class="required"><i class="fas fa-user"></i> Фамилия:</label>
                        <input type="text" name="last_name" value="{last_name}" required 
                               placeholder="Введите фамилию">
                    </div>
                    
                    <div class="form-group">
                        <label class="required"><i class="fas fa-user"></i> Имя:</label>
                        <input type="text" name="first_name" value="{first_name}" required
                               placeholder="Введите имя">
                    </div>
                    
                    <div class="form-group">
                        <label><i class="fas fa-user"></i> Отчество:</label>
                        <input type="text" name="middle_name" value="{middle_name}"
                               placeholder="Введите отчество (необязательно)">
                    </div>
                    
                    <div class="form-group">
                        <div class="checkbox-group">
                            <input type="checkbox" name="is_active" id="is_active" {is_active_checked}>
                            <label for="is_active"><i class="fas fa-toggle-on"></i> Активный сотрудник</label>
                        </div>
                    </div>
                    
                    <div class="form-actions">
                        <button type="submit" class="btn btn-primary">
                            <i class="fas fa-save"></i> Сохранить
                        </button>
                        <a href="/employees" class="btn btn-secondary">
                            <i class="fas fa-times"></i> Отмена
                        </a>
                    </div>
                </form>
            </div>
        </div>
    </body>
    </html>
    """

def generate_employee_cards_html(employee):
    """Генерация HTML для управления картами сотрудника"""
    
    full_name = f"{employee.last_name} {employee.first_name}"
    if employee.middle_name:
        full_name += f" {employee.middle_name}"
    
    active_cards = [c for c in employee.cards if c.is_active]
    inactive_cards = [c for c in employee.cards if not c.is_active]
    
    # Отладочная информация (можно удалить после проверки)
    print(f"Сотрудник: {full_name}, Всего карт: {len(employee.cards)}, Активных: {len(active_cards)}, Неактивных: {len(inactive_cards)}")
    
    html_content = f"""
    <!DOCTYPE html>
    <html lang="ru">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Карты сотрудника</title>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <style>
            * {{
                margin: 0;
                padding: 0;
                box-sizing: border-box;
            }}
            
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                min-height: 100vh;
                padding: 20px;
            }}
            
            .container {{
                max-width: 1000px;
                margin: 0 auto;
                background: white;
                border-radius: 15px;
                overflow: hidden;
                box-shadow: 0 20px 40px rgba(0,0,0,0.1);
            }}
            
            .header {{
                background: linear-gradient(135deg, #FF9800 0%, #F57C00 100%);
                color: white;
                padding: 25px 30px;
            }}
            
            .header-top {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                margin-bottom: 15px;
            }}
            
            .header h1 {{
                font-size: 1.8rem;
                display: flex;
                align-items: center;
                gap: 15px;
            }}
            
            .employee-info {{
                background: rgba(255,255,255,0.1);
                padding: 15px;
                border-radius: 10px;
                margin-top: 15px;
            }}
            
            .nav-tabs {{
                display: flex;
                background: rgba(255,255,255,0.1);
                border-radius: 10px;
                overflow: hidden;
                margin-top: 15px;
            }}
            
            .nav-tab {{
                padding: 10px 20px;
                color: white;
                text-decoration: none;
                font-weight: 500;
                transition: background 0.3s;
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            
            .nav-tab:hover {{
                background: rgba(255,255,255,0.2);
            }}
            
            .content {{
                padding: 30px;
            }}
            
            .section {{
                margin-bottom: 40px;
            }}
            
            .section-title {{
                font-size: 1.3rem;
                color: #333;
                margin-bottom: 20px;
                padding-bottom: 10px;
                border-bottom: 2px solid #FF9800;
                display: flex;
                align-items: center;
                gap: 10px;
            }}
            
            .add-card-form {{
                background: #f8f9fa;
                padding: 20px;
                border-radius: 10px;
                margin-bottom: 30px;
            }}
            
            .form-row {{
                display: flex;
                gap: 15px;
                align-items: flex-end;
            }}
            
            .form-group {{
                flex: 1;
            }}
            
            .form-group label {{
                display: block;
                margin-bottom: 8px;
                font-weight: 500;
                color: #333;
            }}
            
            .form-group input {{
                width: 100%;
                padding: 10px 15px;
                border: 2px solid #ddd;
                border-radius: 8px;
                font-size: 16px;
            }}
            
            .btn {{
                padding: 10px 20px;
                border: none;
                border-radius: 8px;
                font-weight: 500;
                cursor: pointer;
                text-decoration: none;
                display: inline-flex;
                align-items: center;
                gap: 8px;
                transition: all 0.3s;
            }}
            
            .btn-primary {{
                background: #4CAF50;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #45a049;
                transform: translateY(-2px);
            }}
            
            .btn-secondary {{
                background: #2196F3;
                color: white;
            }}
            
            .btn-warning {{
                background: #FF9800;
                color: white;
            }}
            
            .btn-danger {{
                background: #f44336;
                color: white;
            }}
            
            .btn-sm {{
                padding: 6px 12px;
                font-size: 14px;
            }}
            
            .cards-list {{
                display: grid;
                gap: 15px;
            }}
            
            .card-item {{
                background: white;
                border: 2px solid #e0e0e0;
                border-radius: 10px;
                padding: 15px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                transition: all 0.3s;
            }}
            
            .card-item:hover {{
                border-color: #FF9800;
                box-shadow: 0 5px 15px rgba(255,152,0,0.1);
                transform: translateY(-2px);
            }}
            
            .card-item.active {{
                border-color: #4CAF50;
                background: #f1f8e9;
            }}
            
            .card-item.inactive {{
                border-color: #f44336;
                background: #ffebee;
            }}
            
            .card-info {{
                display: flex;
                align-items: center;
                gap: 15px;
                flex-wrap: wrap;
            }}
            
            .card-icon {{
                font-size: 1.5rem;
                color: #666;
            }}
            
            .card-number {{
                font-family: monospace;
                font-size: 1.2rem;
                font-weight: 600;
            }}
            
            .card-status {{
                padding: 4px 12px;
                border-radius: 20px;
                font-size: 14px;
                font-weight: 500;
            }}
            
            .status-active {{
                background: #e8f5e9;
                color: #2e7d32;
            }}
            
            .status-inactive {{
                background: #ffebee;
                color: #c62828;
            }}
            
            .no-cards {{
                text-align: center;
                padding: 40px 20px;
                color: #666;
                background: #f5f5f5;
                border-radius: 10px;
            }}
            
            .no-cards i {{
                font-size: 3rem;
                margin-bottom: 20px;
                color: #ddd;
            }}
            
            .card-actions {{
                display: flex;
                gap: 10px;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-top">
                    <h1><i class="fas fa-id-card"></i> Карты сотрудника</h1>
                    <a href="/employees" class="nav-tab">
                        <i class="fas fa-arrow-left"></i> Назад к списку
                    </a>
                </div>
                
                <div class="employee-info">
                    <h2>{full_name}</h2>
                    <p>ID: #{employee.id} | Статус: {'Активен' if employee.is_active else 'Неактивен'}</p>
                </div>
                
                <div class="nav-tabs">
                    <a href="/employees/edit/{employee.id}" class="nav-tab">
                        <i class="fas fa-edit"></i> Редактировать данные
                    </a>
                </div>
            </div>
            
            <div class="content">
                <div class="section">
                    <h2 class="section-title"><i class="fas fa-plus-circle"></i> Добавить новую карту</h2>
                    
                    <div class="add-card-form">
                        <form method="post" action="/employees/{employee.id}/cards/add">
                            <div class="form-row">
                                <div class="form-group">
                                    <label for="card_number"><i class="fas fa-credit-card"></i> Номер карты:</label>
                                    <input type="text" name="card_number" id="card_number" 
                                           required placeholder="Введите номер карты (например, 002cce9)">
                                </div>
                                <button type="submit" class="btn btn-primary">
                                    <i class="fas fa-plus"></i> Добавить карту
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
                
                <div class="section">
                    <h2 class="section-title"><i class="fas fa-id-card"></i> Активные карты ({len(active_cards)})</h2>
                    
                    <div class="cards-list">
    """
    
    # Добавляем активные карты
    if active_cards:
        for card in active_cards:
            html_content += f"""
                        <div class="card-item active">
                            <div class="card-info">
                                <i class="fas fa-credit-card card-icon"></i>
                                <span class="card-number">{card.card_number}</span>
                                <span class="card-status status-active">Активна</span>
                            </div>
                            <div class="card-actions">
                                <form action="/employees/cards/{card.id}/deactivate" method="post" style="display: inline;">
                                    <button type="submit" class="btn btn-warning btn-sm" 
                                            onclick="return confirm('Деактивировать карту?')">
                                        <i class="fas fa-ban"></i> Деактивировать
                                    </button>
                                </form>
                                <form action="/employees/cards/{card.id}/delete" method="post" style="display: inline;">
                                    <button type="submit" class="btn btn-danger btn-sm" 
                                            onclick="return confirm('Удалить карту?')">
                                        <i class="fas fa-trash"></i> Удалить
                                    </button>
                                </form>
                            </div>
                        </div>
            """
    else:
        html_content += """
                        <div class="no-cards">
                            <i class="fas fa-credit-card"></i>
                            <h3>Нет активных карт</h3>
                            <p>Добавьте карту с помощью формы выше</p>
                        </div>
        """
    
    # Закрываем cards-list для активных карт
    html_content += """
                    </div>
                </div>
                
                <div class="section">
                    <h2 class="section-title"><i class="fas fa-archive"></i> Неактивные карты ({len_inactive})</h2>
                    
                    <div class="cards-list">
    """.replace("{len_inactive}", str(len(inactive_cards)))
    
    # Добавляем неактивные карты
    if inactive_cards:
        for card in inactive_cards:
            html_content += f"""
                        <div class="card-item inactive">
                            <div class="card-info">
                                <i class="fas fa-credit-card card-icon"></i>
                                <span class="card-number">{card.card_number}</span>
                                <span class="card-status status-inactive">Неактивна</span>
                            </div>
                            <div class="card-actions">
                                <form action="/employees/cards/{card.id}/activate" method="post" style="display: inline;">
                                    <button type="submit" class="btn btn-secondary btn-sm">
                                        <i class="fas fa-check-circle"></i> Активировать
                                    </button>
                                </form>
                                <form action="/employees/cards/{card.id}/delete" method="post" style="display: inline;">
                                    <button type="submit" class="btn btn-danger btn-sm" 
                                            onclick="return confirm('Удалить карту?')">
                                        <i class="fas fa-trash"></i> Удалить
                                    </button>
                                </form>
                            </div>
                        </div>
            """
    else:
        html_content += """
                        <div class="no-cards">
                            <i class="fas fa-archive"></i>
                            <h3>Нет неактивных карт</h3>
                        </div>
        """
    
    # Закрываем cards-list для неактивных карт
    html_content += """
                    </div>
                </div>
            </div>
        </div>
    </body>
    </html>
    """
    
    return html_content

@router.post("/employees/cards/{card_id}/deactivate")
def deactivate_card(
    card_id: int,
    db: Session = Depends(get_db)
):
    """Деактивация карты"""
    
    card = db.query(Card).filter(Card.id == card_id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Карта не найдена")
    
    card.is_active = False
    db.commit()
    
    # Перенаправляем обратно на страницу карт сотрудника
    return RedirectResponse(url=f"/employees/{card.employee_id}/cards", status_code=303)

@router.post("/employees/cards/{card_id}/activate")
def activate_card(
    card_id: int,
    db: Session = Depends(get_db)
):
    """Активация карты"""
    
    card = db.query(Card).filter(Card.id == card_id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Карта не найдена")
    
    card.is_active = True
    db.commit()
    
    # Перенаправляем обратно на страницу карт сотрудника
    return RedirectResponse(url=f"/employees/{card.employee_id}/cards", status_code=303)

@router.post("/employees/cards/{card_id}/delete")
def delete_card(
    card_id: int,
    db: Session = Depends(get_db)
):
    """Удаление карты"""
    
    card = db.query(Card).filter(Card.id == card_id).first()
    if not card:
        raise HTTPException(status_code=404, detail="Карта не найдена")
    
    employee_id = card.employee_id
    db.delete(card)
    db.commit()
    
    # Перенаправляем обратно на страницу карт сотрудника
    return RedirectResponse(url=f"/employees/{employee_id}/cards", status_code=303)
