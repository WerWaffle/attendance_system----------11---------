from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from database_models import Device, format_ip_for_display, format_ip_for_storage
from dependencies import get_db

router = APIRouter()

def generate_device_form_html(device=None):
    """Генерация HTML формы для добавления или редактирования устройства"""
    
    is_edit = device is not None
    title = "Редактирование устройства" if is_edit else "Добавление устройства"
    action = f"/devices/edit/{device.id}" if is_edit else "/devices/add"
    
    # Для отображения в форме показываем IP без http://
    ip_value = format_ip_for_display(device.ip) if is_edit else ""
    login_value = device.login if is_edit else ""
    password_value = device.password if is_edit else ""
    sync_value = device.last_sync.strftime('%Y-%m-%dT%H:%M') if is_edit and device.last_sync else ""
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>{title}</title>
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
                max-width: 600px;
                margin: 0 auto;
                background: white;
                border-radius: 15px;
                overflow: hidden;
                box-shadow: 0 20px 40px rgba(0,0,0,0.1);
            }}
            
            .header {{
                background: linear-gradient(135deg, #2196F3 0%, #1976D2 100%);
                color: white;
                padding: 30px;
                text-align: center;
            }}
            
            .header h1 {{
                font-size: 2rem;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 15px;
            }}
            
            .form-container {{
                padding: 30px;
            }}
            
            .form-group {{
                margin-bottom: 20px;
            }}
            
            .form-group label {{
                display: block;
                margin-bottom: 8px;
                font-weight: 600;
                color: #495057;
            }}
            
            .form-control {{
                width: 100%;
                padding: 12px;
                border: 1px solid #ced4da;
                border-radius: 8px;
                font-size: 1rem;
                transition: border-color 0.3s;
            }}
            
            .form-control:focus {{
                border-color: #2196F3;
                outline: none;
                box-shadow: 0 0 0 3px rgba(33, 150, 243, 0.1);
            }}
            
            .input-hint {{
                color: #6c757d;
                font-size: 0.85rem;
                margin-top: 5px;
                display: flex;
                align-items: center;
                gap: 5px;
            }}
            
            .input-hint i {{
                color: #2196F3;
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
                gap: 8px;
            }}
            
            .btn-primary {{
                background: #2196F3;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #0b7dda;
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(33, 150, 243, 0.3);
            }}
            
            .btn-secondary {{
                background: #6c757d;
                color: white;
            }}
            
            .btn-secondary:hover {{
                background: #5a6268;
            }}
            
            .form-actions {{
                display: flex;
                gap: 10px;
                margin-top: 30px;
            }}
            
            .current-time {{
                background: #e3f2fd;
                padding: 15px;
                border-radius: 8px;
                margin-bottom: 20px;
                text-align: center;
                color: #0d47a1;
            }}
            
            .current-time i {{
                color: #2196F3;
            }}
            
            .example {{
                background: #f5f5f5;
                padding: 10px 15px;
                border-radius: 6px;
                margin-bottom: 15px;
                font-size: 0.9rem;
                color: #666;
                border-left: 4px solid #2196F3;
            }}
        </style>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1><i class="fas fa-network-wired"></i> {title}</h1>
            </div>
            
            <div class="form-container">
                <div class="current-time">
                    <i class="fas fa-clock"></i> 
                    Текущее время: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}
                </div>
                
                <div class="example">
                    <i class="fas fa-info-circle"></i> 
                    Пример ввода IP: <strong>192.168.1.100</strong> или <strong>example.com</strong> (http:// добавится автоматически)
                </div>
                
                <form action="{action}" method="post">
                    <div class="form-group">
                        <label for="ip">
                            <i class="fas fa-network-wired"></i> IP-адрес <span style="color: red;">*</span>
                        </label>
                        <input type="text" class="form-control" id="ip" name="ip" 
                               value="{ip_value}" required placeholder="Например: 192.168.1.100">
                        <div class="input-hint">
                            <i class="fas fa-info-circle"></i>
                            Протокол http:// будет добавлен автоматически
                        </div>
                    </div>
                    
                    <div class="form-group">
                        <label for="login">
                            <i class="fas fa-user"></i> Логин <span style="color: red;">*</span>
                        </label>
                        <input type="text" class="form-control" id="login" name="login" 
                               value="{login_value}" required placeholder="Введите логин устройства">
                    </div>
                    
                    <div class="form-group">
                        <label for="password">
                            <i class="fas fa-lock"></i> Пароль <span style="color: red;">*</span>
                        </label>
                        <input type="password" class="form-control" id="password" name="password" 
                               value="{password_value}" required placeholder="Введите пароль">
                    </div>
                    
                    <div class="form-group">
                        <label for="last_sync">
                            <i class="fas fa-sync-alt"></i> Дата последней синхронизации
                        </label>
                        <input type="datetime-local" class="form-control" id="last_sync" name="last_sync" 
                               value="{sync_value}">
                        <div class="input-hint">
                            <i class="fas fa-info-circle"></i>
                            Оставьте пустым, если синхронизация не выполнялась (будет установлено текущее время)
                        </div>
                    </div>
                    
                    <div class="form-actions">
                        <button type="submit" class="btn btn-primary">
                            <i class="fas fa-save"></i> {'Сохранить' if is_edit else 'Добавить'}
                        </button>
                        <a href="/devices" class="btn btn-secondary">
                            <i class="fas fa-times"></i> Отмена
                        </a>
                    </div>
                </form>
            </div>
        </div>
    </body>
    </html>
    """
    
    return html_content

def generate_devices_html(devices):
    """Генерация HTML для списка устройств"""
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Устройства</title>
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
                background: linear-gradient(135deg, #2196F3 0%, #1976D2 100%);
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
            }}
            
            .nav-tab:hover {{
                background: rgba(255,255,255,0.2);
            }}
            
            .nav-tab.active {{
                background: rgba(255,255,255,0.3);
                font-weight: 600;
            }}
            
            .stats-bar {{
                background: #e3f2fd;
                padding: 20px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 15px;
            }}
            
            .stat-item {{
                display: flex;
                align-items: center;
                gap: 10px;
                font-size: 1.1rem;
            }}
            
            .stat-badge {{
                background: #2196F3;
                color: white;
                padding: 8px 16px;
                border-radius: 20px;
                font-weight: bold;
            }}
            
            .controls {{
                padding: 20px;
                background: #f5f5f5;
                display: flex;
                gap: 10px;
                flex-wrap: wrap;
                align-items: center;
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
                gap: 8px;
            }}
            
            .btn-primary {{
                background: #2196F3;
                color: white;
            }}
            
            .btn-primary:hover {{
                background: #0b7dda;
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(33, 150, 243, 0.3);
            }}
            
            .btn-secondary {{
                background: #6c757d;
                color: white;
            }}
            
            .btn-secondary:hover {{
                background: #5a6268;
            }}
            
            .btn-danger {{
                background: #dc3545;
                color: white;
            }}
            
            .btn-danger:hover {{
                background: #c82333;
            }}
            
            .btn-icon {{
                text-decoration: none;
                padding: 8px;
                border-radius: 4px;
                transition: background 0.3s;
                display: inline-block;
            }}
            
            .btn-icon:hover {{
                background: rgba(33, 150, 243, 0.1);
            }}
            
            .table-container {{
                overflow-x: auto;
                padding: 20px;
            }}
            
            table {{
                width: 100%;
                border-collapse: collapse;
                min-width: 900px;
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
            
            .ip-address {{
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            
            .ip-address i {{
                color: #4CAF50;
                font-size: 1.2rem;
            }}
            
            .ip-link {{
                color: #2196F3;
                text-decoration: none;
                font-weight: 500;
            }}
            
            .ip-link:hover {{
                text-decoration: underline;
            }}
            
            .password-masked {{
                font-family: monospace;
                color: #6c757d;
                background: #f5f5f5;
                padding: 4px 8px;
                border-radius: 4px;
                display: inline-block;
            }}
            
            .sync-status {{
                display: inline-flex;
                align-items: center;
                gap: 5px;
            }}
            
            .sync-status i {{
                color: #4CAF50;
            }}
            
            .sync-status.warning i {{
                color: #FF9800;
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
                
                .controls {{
                    justify-content: center;
                }}
                
                .container {{
                    margin: 10px;
                    border-radius: 10px;
                }}
            }}
        </style>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    </head>
    <body>
        <div class="container">
            <div class="header">
                <div class="header-top">
                    <h1><i class="fas fa-network-wired"></i> Устройства</h1>
                    <div class="nav-tabs">
                        <a href="/" class="nav-tab">
                            <i class="fas fa-clipboard-list"></i> Посещаемость
                        </a>
                        <a href="/attendance/summary" class="nav-tab">
                            <i class="fas fa-chart-pie"></i> Общее время
                        </a>
                        <a href="/employees" class="nav-tab">
                            <i class="fas fa-users"></i> Сотрудники
                        </a>
                        <a href="/devices" class="nav-tab active">
                            <i class="fas fa-network-wired"></i> Устройства
                        </a>
                        <a href="/sync" class="nav-tab">
    <i class="fas fa-sync-alt"></i> Синхронизация
</a>
                    </div>
                </div>
            </div>
            
            <div class="stats-bar">
                <div class="stat-item">
                    <i class="fas fa-microchip"></i>
                    <span>Всего устройств:</span>
                    <span class="stat-badge">{len(devices)}</span>
                </div>
                <div class="stat-item">
                    <i class="fas fa-clock"></i>
                    <span>Обновлено:</span>
                    <span>{datetime.now().strftime('%d.%m.%Y %H:%M:%S')}</span>
                </div>
            </div>
            
            <div class="controls">
                <button onclick="location.reload()" class="btn btn-primary">
                    <i class="fas fa-sync-alt"></i> Обновить
                </button>
                <a href="/devices/add" class="btn btn-primary">
                    <i class="fas fa-plus"></i> Добавить устройство
                </a>
            </div>
            
            <div class="table-container">
    """
    
    if devices:
        html_content += """
                <table>
                    <thead>
                        <tr>
                            <th><i class="fas fa-hashtag"></i> ID</th>
                            <th><i class="fas fa-network-wired"></i> IP-адрес</th>
                            <th><i class="fas fa-user"></i> Логин</th>
                            <th><i class="fas fa-lock"></i> Пароль</th>
                            <th><i class="fas fa-sync-alt"></i> Последняя синхронизация</th>
                            <th><i class="fas fa-tools"></i> Действия</th>
                        </tr>
                    </thead>
                    <tbody>
        """
        
        for device in devices:
            # Форматируем IP для отображения (без http://)
            display_ip = format_ip_for_display(device.ip)
            
            # Маскируем пароль
            masked_password = "•" * len(device.password) if device.password else ""
            
            # Форматируем дату синхронизации
            if device.last_sync:
                sync_time = device.last_sync.strftime('%d.%m.%Y %H:%M')
                # Проверяем, была ли синхронизация сегодня
                if device.last_sync.date() == datetime.now().date():
                    sync_class = "sync-status"
                    sync_icon = "<i class='fas fa-check-circle' style='color: #4CAF50;'></i>"
                else:
                    sync_class = "sync-status warning"
                    sync_icon = "<i class='fas fa-exclamation-triangle' style='color: #FF9800;'></i>"
            else:
                sync_time = "Не синхронизировано"
                sync_class = "sync-status warning"
                sync_icon = "<i class='fas fa-exclamation-circle' style='color: #f44336;'></i>"
            
            html_content += f"""
                        <tr>
                            <td><strong>#{device.id}</strong></td>
                            <td>
                                <div class="ip-address">
                                    <i class="fas fa-wifi"></i>
                                    <a href="{device.ip}" target="_blank" class="ip-link" title="Открыть в браузере">
                                        {display_ip}
                                    </a>
                                </div>
                            </td>
                            <td><i class="fas fa-user"></i> {device.login}</td>
                            <td><span class="password-masked">{masked_password}</span></td>
                            <td class="{sync_class}">{sync_icon} {sync_time}</td>
                            <td>
                                <a href="/devices/edit/{device.id}" class="btn-icon" title="Редактировать">
                                    <i class="fas fa-edit" style="color: #2196F3;"></i>
                                </a>
                                <a href="/devices/sync/{device.id}" class="btn-icon" title="Синхронизировать">
                                    <i class="fas fa-sync-alt" style="color: #4CAF50;"></i>
                                </a>
                                <form action="/devices/delete/{device.id}" method="post" style="display: inline;" 
                                      onsubmit="return confirm('Вы уверены, что хотите удалить это устройство?')">
                                    <button type="submit" class="btn-icon" title="Удалить" 
                                            style="background: none; border: none; cursor: pointer; padding: 8px;">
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
                    <h2><i class="fas fa-network-wired"></i> Нет устройств</h2>
                    <p>В системе пока не зарегистрировано ни одного устройства.</p>
                    <p style="margin-top: 20px;">
                        <a href="/devices/add" class="btn btn-primary">
                            <i class="fas fa-plus"></i> Добавить устройство
                        </a>
                    </p>
                </div>
        """
    
    html_content += """
            </div>
            
            <div class="footer">
                <p>© 2026 Система учета посещаемости • Устройства</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    return html_content

@router.get("/devices", response_class=HTMLResponse)
def list_devices(
    request: Request,
    db: Session = Depends(get_db)
):
    """Список всех устройств"""
    
    devices = db.query(Device).order_by(Device.id).all()
    return HTMLResponse(content=generate_devices_html(devices))

@router.get("/devices/add", response_class=HTMLResponse)
def add_device_form():
    """Форма добавления нового устройства"""
    return HTMLResponse(content=generate_device_form_html())

@router.post("/devices/add")
def add_device(
    request: Request,
    db: Session = Depends(get_db),
    ip: str = Form(...),
    login: str = Form(...),
    password: str = Form(...),
    last_sync: Optional[str] = Form(None)
):
    """Добавление нового устройства"""
    
    try:
        # Форматируем IP для хранения (добавляем http://)
        formatted_ip = format_ip_for_storage(ip)
        
        # Преобразуем дату синхронизации, если она указана
        last_sync_dt = None
        if last_sync:
            last_sync_dt = datetime.fromisoformat(last_sync.replace('T', ' '))
        else:
            last_sync_dt = datetime.now()
        
        # Проверяем, не существует ли устройство с таким IP
        existing_device = db.query(Device).filter(Device.ip == formatted_ip).first()
        if existing_device:
            return HTMLResponse(content=f"""
                <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                    <h2><i class='fas fa-exclamation-triangle'></i> Ошибка</h2>
                    <p>Устройство с IP "{ip}" уже существует</p>
                    <p><small>(в базе: {formatted_ip})</small></p>
                    <a href="/devices/add" class="btn btn-primary" style="margin-top: 20px;">Вернуться</a>
                </div>
            """)
        
        # Создаем новое устройство
        new_device = Device(
            ip=formatted_ip,
            login=login,
            password=password,
            last_sync=last_sync_dt
        )
        
        db.add(new_device)
        db.commit()
        db.refresh(new_device)
        
        return RedirectResponse(url="/devices", status_code=303)
        
    except Exception as e:
        db.rollback()
        return HTMLResponse(content=f"""
            <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                <h2><i class='fas fa-exclamation-triangle'></i> Ошибка при добавлении</h2>
                <p>{str(e)}</p>
                <a href="/devices/add" class="btn btn-primary" style="margin-top: 20px;">Вернуться к форме</a>
            </div>
        """)

@router.get("/devices/edit/{device_id}", response_class=HTMLResponse)
def edit_device_form(
    device_id: int,
    db: Session = Depends(get_db)
):
    """Форма редактирования устройства"""
    
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        return HTMLResponse(content="Устройство не найдено", status_code=404)
    
    return HTMLResponse(content=generate_device_form_html(device))

@router.post("/devices/edit/{device_id}")
def edit_device(
    device_id: int,
    db: Session = Depends(get_db),
    ip: str = Form(...),
    login: str = Form(...),
    password: str = Form(...),
    last_sync: Optional[str] = Form(None)
):
    """Редактирование устройства"""
    
    try:
        device = db.query(Device).filter(Device.id == device_id).first()
        if not device:
            raise HTTPException(status_code=404, detail="Устройство не найдено")
        
        # Форматируем IP для хранения
        formatted_ip = format_ip_for_storage(ip)
        
        # Проверяем, не занят ли IP другим устройством
        if formatted_ip != device.ip:
            existing_device = db.query(Device).filter(Device.ip == formatted_ip).first()
            if existing_device:
                return HTMLResponse(content=f"""
                    <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                        <h2><i class='fas fa-exclamation-triangle'></i> Ошибка</h2>
                        <p>Устройство с IP "{ip}" уже существует</p>
                        <p><small>(в базе: {formatted_ip})</small></p>
                        <a href="/devices/edit/{device_id}" class="btn btn-primary" style="margin-top: 20px;">Вернуться к редактированию</a>
                    </div>
                """)
        
        # Преобразуем дату синхронизации, если она указана
        last_sync_dt = None
        if last_sync:
            last_sync_dt = datetime.fromisoformat(last_sync.replace('T', ' '))
        
        # Обновляем данные
        device.ip = formatted_ip
        device.login = login
        device.password = password
        if last_sync_dt:
            device.last_sync = last_sync_dt
        
        db.commit()
        db.refresh(device)
        
        return RedirectResponse(url="/devices", status_code=303)
        
    except Exception as e:
        db.rollback()
        return HTMLResponse(content=f"""
            <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                <h2><i class='fas fa-exclamation-triangle'></i> Ошибка при редактировании</h2>
                <p>{str(e)}</p>
                <a href="/devices/edit/{device_id}" class="btn btn-primary" style="margin-top: 20px;">Вернуться к редактированию</a>
            </div>
        """)

@router.post("/devices/delete/{device_id}")
def delete_device(
    device_id: int,
    db: Session = Depends(get_db)
):
    """Удаление устройства"""
    
    try:
        device = db.query(Device).filter(Device.id == device_id).first()
        if not device:
            raise HTTPException(status_code=404, detail="Устройство не найдено")
        
        db.delete(device)
        db.commit()
        
        return RedirectResponse(url="/devices", status_code=303)
        
    except Exception as e:
        db.rollback()
        return HTMLResponse(content=f"""
            <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                <h2><i class='fas fa-exclamation-triangle'></i> Ошибка при удалении</h2>
                <p>{str(e)}</p>
                <a href="/devices" class="btn btn-primary" style="margin-top: 20px;">Вернуться к списку</a>
            </div>
        """)

@router.get("/devices/sync/{device_id}")
def sync_device(
    device_id: int,
    db: Session = Depends(get_db)
):
    """Синхронизация устройства (обновление времени последней синхронизации)"""
    
    try:
        device = db.query(Device).filter(Device.id == device_id).first()
        if not device:
            raise HTTPException(status_code=404, detail="Устройство не найдено")
        
        device.last_sync = datetime.now()
        db.commit()
        
        return RedirectResponse(url="/devices", status_code=303)
        
    except Exception as e:
        db.rollback()
        return HTMLResponse(content=f"""
            <div style="color: red; padding: 20px; text-align: center; background: white; border-radius: 10px; margin: 20px;">
                <h2><i class='fas fa-exclamation-triangle'></i> Ошибка при синхронизации</h2>
                <p>{str(e)}</p>
                <a href="/devices" class="btn btn-primary" style="margin-top: 20px;">Вернуться к списку</a>
            </div>
        """)

@router.get("/sync", response_class=HTMLResponse)
def sync_control_page(db: Session = Depends(get_db)):
    """Страница управления синхронизацией устройств"""
    
    devices = db.query(Device).all()
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Управление синхронизацией</title>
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
                max-width: 1000px;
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
                text-align: center;
            }}
            
            .header h1 {{
                font-size: 2rem;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 15px;
            }}
            
            .content {{
                padding: 30px;
            }}
            
            .sync-controls {{
                display: flex;
                gap: 15px;
                margin-bottom: 30px;
                justify-content: center;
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
                gap: 8px;
            }}
            
            .btn-success {{
                background: #4CAF50;
                color: white;
            }}
            
            .btn-danger {{
                background: #f44336;
                color: white;
            }}
            
            .btn-info {{
                background: #2196F3;
                color: white;
            }}
            
            .btn:hover {{
                transform: translateY(-2px);
                box-shadow: 0 5px 15px rgba(0,0,0,0.2);
            }}
            
            .status-card {{
                background: #f5f5f5;
                padding: 20px;
                border-radius: 10px;
                margin-bottom: 30px;
                text-align: center;
            }}
            
            .status-card.running {{
                background: #e8f5e9;
                border-left: 4px solid #4CAF50;
            }}
            
            .status-card.stopped {{
                background: #ffebee;
                border-left: 4px solid #f44336;
            }}
            
            .status-icon {{
                font-size: 2rem;
                margin-bottom: 10px;
            }}
            
            .device-list {{
                list-style: none;
            }}
            
            .device-item {{
                background: #f8f9fa;
                border: 1px solid #dee2e6;
                border-radius: 8px;
                padding: 15px;
                margin-bottom: 10px;
                display: flex;
                justify-content: space-between;
                align-items: center;
            }}
            
            .device-info {{
                display: flex;
                align-items: center;
                gap: 15px;
            }}
            
            .device-ip {{
                font-weight: bold;
                color: #2196F3;
            }}
            
            .device-sync-time {{
                color: #6c757d;
                font-size: 0.9rem;
            }}
            
            .sync-now-btn {{
                padding: 6px 12px;
                background: #FF9800;
                color: white;
                border: none;
                border-radius: 4px;
                cursor: pointer;
                font-size: 0.9rem;
            }}
        </style>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <script>
            async function checkSyncStatus() {{
                const response = await fetch('/api/sync/status');
                const data = await response.json();
                
                const statusCard = document.getElementById('sync-status');
                const statusIcon = document.getElementById('status-icon');
                const statusText = document.getElementById('status-text');
                
                if (data.status === 'running') {{
                    statusCard.className = 'status-card running';
                    statusIcon.className = 'fas fa-play-circle status-icon';
                    statusIcon.style.color = '#4CAF50';
                    statusText.innerHTML = 'Синхронизация запущена (активна)';
                }} else {{
                    statusCard.className = 'status-card stopped';
                    statusIcon.className = 'fas fa-stop-circle status-icon';
                    statusIcon.style.color = '#f44336';
                    statusText.innerHTML = 'Синхронизация остановлена';
                }}
            }}
            
            async function startSync() {{
                await fetch('/api/sync/start', {{ method: 'POST' }});
                checkSyncStatus();
            }}
            
            async function stopSync() {{
                await fetch('/api/sync/stop', {{ method: 'POST' }});
                checkSyncStatus();
            }}
            
            async function syncDevice(deviceId) {{
                if(confirm('Запустить синхронизацию для этого устройства?')) {{
                    const response = await fetch(`/api/sync/device/${{deviceId}}`, {{ method: 'POST' }});
                    const data = await response.json();
                    alert(data.message);
                }}
            }}
            
            setInterval(checkSyncStatus, 5000);
        </script>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1><i class="fas fa-sync-alt"></i> Управление синхронизацией</h1>
                <a href="/devices" style="color: white; text-decoration: none; margin-top: 10px; display: block;">
                    <i class="fas fa-arrow-left"></i> Назад к устройствам
                </a>
            </div>
            
            <div class="content">
                <div class="sync-controls">
                    <button onclick="startSync()" class="btn btn-success">
                        <i class="fas fa-play"></i> Запустить синхронизацию
                    </button>
                    <button onclick="stopSync()" class="btn btn-danger">
                        <i class="fas fa-stop"></i> Остановить синхронизацию
                    </button>
                </div>
                
                <div id="sync-status" class="status-card">
                    <div id="status-icon" class="fas fa-sync-alt status-icon"></div>
                    <div id="status-text">Проверка статуса...</div>
                </div>
                
                <h3><i class="fas fa-list"></i> Устройства ({len(devices)})</h3>
                
                <ul class="device-list">
    """
    
    for device in devices:
        last_sync_str = device.last_sync.strftime('%d.%m.%Y %H:%M') if device.last_sync else 'Никогда'
        display_ip = format_ip_for_display(device.ip)
        
        html_content += f"""
                    <li class="device-item">
                        <div class="device-info">
                            <i class="fas fa-network-wired"></i>
                            <span class="device-ip">{display_ip}</span>
                            <span class="device-sync-time">
                                <i class="far fa-clock"></i> Последняя синхронизация: {last_sync_str}
                            </span>
                        </div>
                        <button onclick="syncDevice({device.id})" class="sync-now-btn">
                            <i class="fas fa-sync-alt"></i> Синхронизировать сейчас
                        </button>
                    </li>
        """
    
    html_content += """
                </ul>
            </div>
        </div>
    </body>
    </html>
    """
    
    return HTMLResponse(content=html_content)
