import logging
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import Depends
from sqlalchemy.orm import Session

from config import SYNC_ON_STARTUP
from dahua_api import DahuaAPI
from database_models import AttendanceRecord, Card, Device

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def clean_false_reopens(db: Session, employee_ids: Optional[List[int]] = None) -> int:
    """
    Remove false "reopened" shifts:
    open records where time_in exactly equals time_out of a previous record
    for the same employee.
    """
    query = db.query(AttendanceRecord).filter(AttendanceRecord.time_out.is_(None))
    if employee_ids:
        query = query.filter(AttendanceRecord.employee_id.in_(employee_ids))

    open_records = query.all()
    deleted_count = 0

    for open_record in open_records:
        previous_closed = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == open_record.employee_id,
            AttendanceRecord.id != open_record.id,
            AttendanceRecord.time_out == open_record.time_in,
        ).first()

        if previous_closed:
            db.delete(open_record)
            deleted_count += 1
            logger.info(
                "Deleted false reopen record ID %s for employee %s at %s",
                open_record.id,
                open_record.employee_id,
                open_record.time_in,
            )

    return deleted_count


def clean_existing_duplicates(db: Session) -> int:
    from sqlalchemy import func

    cleaned_count = 0

    duplicates = db.query(
        AttendanceRecord.employee_id,
        AttendanceRecord.time_in,
        func.count(AttendanceRecord.id).label("count"),
    ).group_by(
        AttendanceRecord.employee_id,
        AttendanceRecord.time_in,
    ).having(func.count(AttendanceRecord.id) > 1).all()

    for emp_id, time_in, _count in duplicates:
        records = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == emp_id,
            AttendanceRecord.time_in == time_in,
        ).order_by(AttendanceRecord.id).all()

        main_record = records[0]
        for record in records[1:]:
            if record.time_out and not main_record.time_out:
                main_record.time_out = record.time_out
            db.delete(record)
            cleaned_count += 1
            logger.info(f"Deleted duplicate record ID {record.id} for employee {emp_id} at {time_in}")

    suspicious = db.query(AttendanceRecord).filter(
        AttendanceRecord.time_out.isnot(None),
        AttendanceRecord.time_out <= AttendanceRecord.time_in + timedelta(minutes=1),
    ).all()

    for record in suspicious:
        logger.warning(
            f"Suspicious record ID {record.id}: in={record.time_in}, out={record.time_out}"
        )

    cleaned_count += clean_false_reopens(db)

    db.commit()
    return cleaned_count


class DeviceSyncManager:
    def __init__(self, session_local):
        self.SessionLocal = session_local
        self.sync_threads = []
        self.running = False

    def get_all_devices(self) -> List[Device]:
        db = self.SessionLocal()
        try:
            devices = db.query(Device).all()
            db.expunge_all()
            return devices
        finally:
            db.close()

    def start_sync(self):
        self.running = True
        devices = self.get_all_devices()
        logger.info(f"Starting sync for {len(devices)} devices")

        for device in devices:
            thread = threading.Thread(
                target=self._sync_device_loop,
                args=(device,),
                name=f"Device-{device.id}-{device.ip}",
            )
            thread.daemon = True
            thread.start()
            self.sync_threads.append(thread)
            logger.info(f"Started thread for device {device.ip}")

    def stop_sync(self):
        self.running = False
        logger.info("Stopping device sync...")

    def _sync_device_loop(self, device: Device):
        logger.info(f"Starting sync loop for device {device.ip}")

        while self.running:
            try:
                self._sync_device(device.id)
            except Exception as e:
                logger.error(f"Sync error for device {device.ip}: {e}")

            for _ in range(300):
                if not self.running:
                    break
                time.sleep(1)

    def _sync_device(self, device_id: int):
        db = self.SessionLocal()
        try:
            device = db.query(Device).filter(Device.id == device_id).first()
            if not device:
                logger.error(f"Device with ID {device_id} not found")
                return

            api = DahuaAPI(device.ip, device.login, device.password)

            cards = db.query(Card).filter(Card.is_active.is_(True)).all()
            card_numbers = {card.card_number: card.employee_id for card in cards}

            last_sync_time = device.last_sync
            last_record_time = None
            if hasattr(AttendanceRecord, "device_id"):
                last_record = db.query(AttendanceRecord).filter(
                    AttendanceRecord.device_id == device_id
                ).order_by(AttendanceRecord.time_in.desc()).first()
                if last_record:
                    last_record_time = last_record.time_in

            if last_sync_time:
                start_time = last_sync_time - timedelta(minutes=1)
            elif last_record_time:
                start_time = last_record_time - timedelta(minutes=1)
            else:
                start_time = datetime.now() - timedelta(days=7)
            end_time = datetime.now()

            response = api.get_control_card_rec(start_time=start_time, end_time=end_time)

            if response and response.get("status_code") == 200:
                all_records = response.get("records", [])

                existing_records = db.query(AttendanceRecord).filter(
                    AttendanceRecord.time_in >= start_time
                ).all()
                existing_times = {(r.employee_id, r.time_in) for r in existing_records}

                new_records = []
                for record in all_records:
                    card_no = record.get("card_no")
                    event_time = record.get("create_time")
                    if not card_no or not event_time or card_no not in card_numbers:
                        continue

                    employee_id = card_numbers[card_no]
                    if (employee_id, event_time) in existing_times:
                        continue
                    if last_sync_time and event_time < last_sync_time - timedelta(minutes=5):
                        continue

                    new_records.append(record)

                if new_records:
                    self._process_records(db, new_records, card_numbers, device.id)

                device.last_sync = datetime.now()
                db.add(device)
                db.commit()
            else:
                logger.warning(f"Failed to fetch records: {response}")

        except Exception as e:
            logger.error(f"Sync processing error: {e}")
            db.rollback()
        finally:
            db.close()

    def _process_records(
        self,
        db: Session,
        records: List[Dict],
        card_numbers: Dict[str, int],
        device_id: int,
    ) -> int:
        del device_id

        new_count = 0
        min_interval_seconds = 30

        sorted_records = sorted(
            [r for r in records if r.get("create_time")],
            key=lambda x: x["create_time"],
        )

        employee_events = defaultdict(list)
        for record in sorted_records:
            card_no = record.get("card_no")
            event_time = record.get("create_time")
            if not card_no or not event_time or card_no not in card_numbers:
                continue

            employee_id = card_numbers[card_no]
            employee_events[employee_id].append({"time": event_time, "record": record})

        for employee_id, events in employee_events.items():
            events.sort(key=lambda x: x["time"])
            # Some devices return duplicate swipes with the exact same timestamp.
            # Keep only one event per timestamp to avoid close+reopen at the same time.
            deduped_events = []
            seen_event_times = set()
            for event in events:
                event_time = event["time"]
                if event_time in seen_event_times:
                    continue
                seen_event_times.add(event_time)
                deduped_events.append(event)

            last_record = db.query(AttendanceRecord).filter(
                AttendanceRecord.employee_id == employee_id,
                AttendanceRecord.time_out.is_(None),
            ).order_by(AttendanceRecord.time_in.desc()).first()

            for event in deduped_events:
                event_time = event["time"]

                if last_record and last_record.time_out is None:
                    time_diff = (event_time - last_record.time_in).total_seconds()
                    if time_diff < min_interval_seconds:
                        continue

                    last_record.time_out = event_time
                    new_count += 1
                    last_record = None
                else:
                    new_record = AttendanceRecord(
                        employee_id=employee_id,
                        time_in=event_time,
                        time_out=None,
                    )
                    db.add(new_record)
                    new_count += 1
                    last_record = new_record

        cleaned_false_reopens = clean_false_reopens(db, list(employee_events.keys()))

        if new_count > 0 or cleaned_false_reopens > 0:
            db.commit()

        return new_count


def clean_duplicate_records(db: Session) -> int:
    from sqlalchemy import func

    duplicates = db.query(
        AttendanceRecord.employee_id,
        AttendanceRecord.time_in,
        func.count(AttendanceRecord.id).label("count"),
    ).group_by(
        AttendanceRecord.employee_id,
        AttendanceRecord.time_in,
    ).having(func.count(AttendanceRecord.id) > 1).all()

    deleted_count = 0
    for emp_id, time_in, _count in duplicates:
        records = db.query(AttendanceRecord).filter(
            AttendanceRecord.employee_id == emp_id,
            AttendanceRecord.time_in == time_in,
        ).order_by(AttendanceRecord.id).all()

        for record in records[1:]:
            db.delete(record)
            deleted_count += 1
            logger.info(f"Deleted duplicate record ID {record.id} for employee {emp_id} at {time_in}")

    db.commit()
    return deleted_count


class DeviceSyncIntegration:
    def __init__(self, app, session_local, get_db_dependency):
        self.app = app
        self.session_local = session_local
        self.get_db = get_db_dependency
        self.sync_manager = None
        self._setup_routes()

    def _setup_routes(self):
        @self.app.post("/api/sync/start")
        def start_sync():
            if not self.sync_manager:
                self.sync_manager = DeviceSyncManager(self.session_local)
                self.sync_manager.start_sync()
                return {"status": "started", "message": "Синхронизация запущена"}
            return {"status": "already_running", "message": "Синхронизация уже запущена"}

        @self.app.post("/api/sync/stop")
        def stop_sync():
            if self.sync_manager:
                self.sync_manager.stop_sync()
                self.sync_manager = None
                return {"status": "stopped", "message": "Синхронизация остановлена"}
            return {"status": "not_running", "message": "Синхронизация не запущена"}

        @self.app.get("/api/sync/status")
        def sync_status():
            if self.sync_manager and self.sync_manager.running:
                return {"status": "running", "devices_count": len(self.sync_manager.sync_threads)}
            return {"status": "stopped"}

        @self.app.post("/api/sync/device/{device_id}")
        def sync_device_now(device_id: int, db: Session = Depends(self.get_db)):
            device = db.query(Device).filter(Device.id == device_id).first()
            if not device:
                return {"status": "error", "message": "Устройство не найдено"}

            cards = db.query(Card).filter(Card.is_active.is_(True)).all()
            card_numbers = {card.card_number: card.employee_id for card in cards}

            try:
                api = DahuaAPI(device.ip, device.login, device.password)
                start_time = datetime.now() - timedelta(days=1)
                response = api.get_control_card_rec(start_time=start_time, end_time=datetime.now())

                if response and response.get("status_code") == 200:
                    records = response.get("records", [])

                    existing_records = db.query(AttendanceRecord).filter(
                        AttendanceRecord.time_in >= start_time
                    ).all()
                    existing_times = {(r.employee_id, r.time_in) for r in existing_records}

                    last_sync_time = device.last_sync
                    filtered_records = []
                    duplicate_count = 0
                    for record in records:
                        card_no = record.get("card_no")
                        event_time = record.get("create_time")
                        if not card_no or not event_time:
                            continue
                        if card_no not in card_numbers:
                            continue

                        employee_id = card_numbers[card_no]
                        if (employee_id, event_time) in existing_times:
                            duplicate_count += 1
                            continue
                        if last_sync_time and event_time < last_sync_time - timedelta(minutes=5):
                            continue

                        filtered_records.append(record)

                    temp_manager = DeviceSyncManager(self.session_local)
                    new_count = temp_manager._process_records(
                        db,
                        filtered_records,
                        card_numbers,
                        device_id,
                    )

                    device.last_sync = datetime.now()
                    db.commit()

                    return {
                        "status": "success",
                        "message": (
                            f"Устройство {device.ip} синхронизировано, добавлено {new_count} записей"
                        ),
                    }

                return {"status": "error", "message": "Не удалось получить данные с устройства"}
            except Exception as e:
                return {"status": "error", "message": f"Ошибка: {str(e)}"}

        @self.app.post("/api/sync/clean-duplicates")
        def clean_duplicates(db: Session = Depends(self.get_db)):
            try:
                deleted = clean_existing_duplicates(db)
                return {
                    "status": "success",
                    "message": f"Обработано {deleted} дублирующихся записей",
                }
            except Exception as e:
                return {"status": "error", "message": f"Ошибка при очистке: {str(e)}"}

        @self.app.post("/api/sync/clean-duplicates")
        def clean_duplicates_fallback(db: Session = Depends(self.get_db)):
            try:
                deleted = clean_duplicate_records(db)
                return {
                    "status": "success",
                    "message": f"Удалено {deleted} дублирующихся записей",
                }
            except Exception as e:
                return {"status": "error", "message": f"Ошибка при очистке: {str(e)}"}


def setup_device_sync(app, session_local, get_db_dependency):
    integration = DeviceSyncIntegration(app, session_local, get_db_dependency)

    @app.on_event("startup")
    def start_sync_on_startup():
        if not SYNC_ON_STARTUP:
            logger.info("Device sync startup is disabled by SYNC_ON_STARTUP")
            return
        logger.info("Starting device sync on startup")
        integration.sync_manager = DeviceSyncManager(session_local)
        integration.sync_manager.start_sync()

    @app.on_event("shutdown")
    def stop_sync_on_shutdown():
        logger.info("Stopping device sync")
        if integration.sync_manager:
            integration.sync_manager.stop_sync()

    return integration
