from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    chassi,
    clothing,
    dispo,
    driver_vacation,
    driver_instructions,
    fahrer,
    files,
    inspections,
    instruction_protocols,
    inventory,
    lkw,
    notifications,
    references,
    tasks,
    users,
    vacations,
    vehicle_history,
    vehicle_messages,
    websockets,
)

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(fahrer.router)
api_router.include_router(lkw.router)
api_router.include_router(chassi.router)
api_router.include_router(tasks.router)
api_router.include_router(dispo.router)
api_router.include_router(notifications.router)
api_router.include_router(inventory.router, prefix="/inventory")
api_router.include_router(clothing.router, prefix="/clothing")
api_router.include_router(vacations.router, prefix="/vacations")
api_router.include_router(files.router)
api_router.include_router(references.router, prefix="/references")
api_router.include_router(inspections.router, prefix="/inspections")
api_router.include_router(vehicle_messages.router, prefix="/messages")
api_router.include_router(vehicle_history.router, prefix="/vehicle-history")
api_router.include_router(driver_vacation.router, prefix="/driver-vacations")
# protocols до /{id}, чтобы "protocols" не перехватывался как instruction_id
api_router.include_router(
    instruction_protocols.router,
    prefix="/driver_instructions/protocols",
    tags=["Instruction Protocols"],
)
api_router.include_router(driver_instructions.router, prefix="/driver_instructions", tags=["Driver Instructions"])
api_router.include_router(websockets.router)
