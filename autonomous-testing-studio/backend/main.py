from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from backend.startup import initialize_application_database

from backend.routers.projects import router as projects_router
from backend.routers.documents import router as documents_router
from backend.routers.requirements import router as requirements_router
from backend.routers.requirement_reviews import router as requirement_reviews_router
from backend.routers.test_cases import router as test_cases_router
from backend.routers.execution_readiness import router as execution_readiness_router
from backend.routers.project_authorizations import router as project_authorizations_router
from backend.routers.execution_steps import router as execution_steps_router
from backend.routers.test_execution import router as test_execution_router
from backend.routers.execution_history import router as execution_history_router
from backend.routers.execution_analytics import router as execution_analytics_router
from backend.routers.javascript_scripts import router as javascript_scripts_router
from backend.routers.authentication import router as authentication_router
from backend.routers.user_management import router as user_management_router
from backend.auth.config import AUTH_SETTINGS


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_application_database()
    yield

app = FastAPI(
    title="AI Autonomous Testing Studio",
    description="AI-powered requirement analysis and autonomous browser testing",
    version="0.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[AUTH_SETTINGS.frontend_base_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(authentication_router)
app.include_router(user_management_router)
app.include_router(projects_router)
app.include_router(documents_router)
app.include_router(requirements_router)
app.include_router(requirement_reviews_router)
app.include_router(test_cases_router)
app.include_router(javascript_scripts_router)
app.include_router(execution_readiness_router)
app.include_router(project_authorizations_router)
app.include_router(execution_steps_router)
app.include_router(test_execution_router)
app.include_router(execution_history_router)
app.include_router(execution_analytics_router)






@app.get("/")
def root():
    return {
        "message": "Welcome to AI Autonomous Testing Studio",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "autonomous-testing-studio"
    }
from backend.routers.dom_discovery import router as dom_discovery_router

app.include_router(dom_discovery_router)
