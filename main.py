from fastapi import FastAPI

from database_models import AttendanceRecord, Base, DATABASE_URL, SessionLocal, engine
from dependencies import get_db
from device_sync import setup_device_sync
from routers.attendance import router as attendance_router
from routers.devices import router as devices_router
from routers.employees import router as employees_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Attendance System API",
    description="??????? ????? ????????????",
    version="1.0.0"
)

sync_integration = setup_device_sync(app, SessionLocal, get_db)

app.include_router(employees_router)
app.include_router(attendance_router)
app.include_router(devices_router)


if __name__ == "__main__":
    import uvicorn

    print("\n" + "=" * 60)
    print("??????? ????? ????????????")
    print("=" * 60)
    print(f"???? ??????: {DATABASE_URL}")
    print(f"???????: {AttendanceRecord.__tablename__}")
    print("=" * 60)
    print("\n????????? ?????????:")
    print("  ? http://localhost:8000/ - ???????? ??????? (HTML)")
    print("  ? http://localhost:8000/api/records - API ?????? (JSON)")
    print("  ? http://localhost:8000/health - ???????? ?????????")
    print("\n?????? ???????...")
    print("=" * 60 + "\n")

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
