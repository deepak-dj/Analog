from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import date
from enum import Enum


class ComplexityLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


class LaunchType(str, Enum):
    SOFT_LAUNCH = "soft_launch"
    FULL_LAUNCH = "full_launch"


class MoleculeType(str, Enum):
    SMALL_MOLECULE = "small_molecule"
    BIOLOGICS = "biologics"


class RouteOfAdministration(str, Enum):
    ORAL = "oral"
    IV = "iv"
    SUBCUTANEOUS = "subcutaneous"
    INTRAMUSCULAR = "intramuscular"
    OTHER = "other"


class LOECriteriaRequest(BaseModel):
    """Request model for Level of Effort (LOE) criteria - simplified"""
    
    project_name: str = Field(..., description="Name of the project")
    technical_complexity: ComplexityLevel = Field(..., description="Technical complexity level")
    data_availability: bool = Field(..., description="Whether required data is available")
    integration_effort: ComplexityLevel = Field(..., description="Integration complexity level")
    estimated_hours: Optional[float] = Field(None, ge=0, description="Estimated hours if known")
    team_size: Optional[int] = Field(None, ge=1, description="Number of team members")
    similar_projects: Optional[List[str]] = Field(default=[], description="List of similar project names")
    technology_stack: Optional[List[str]] = Field(default=[], description="Technologies to be used")
    dependencies: Optional[List[str]] = Field(default=[], description="External dependencies")
    additional_notes: Optional[str] = Field(None, description="Any additional context")

    class Config:
        json_schema_extra = {
            "example": {
                "project_name": "Analytics Dashboard",
                "technical_complexity": "medium",
                "data_availability": True,
                "integration_effort": "low",
                "estimated_hours": 120.0,
                "team_size": 3,
                "similar_projects": ["Sales Dashboard", "Marketing Analytics"],
                "technology_stack": ["Python", "Flask", "React"],
                "dependencies": ["Data API", "Auth Service"]
            }
        }


class LaunchCriteriaRequest(BaseModel):
    """Request model for Launch criteria - comprehensive analog database fields"""
    
    # Basic Product Information
    therapy_area: str = Field(..., description="Therapeutic area")
    indication: str = Field(..., description="Indication")
    brand: str = Field(..., description="Brand name")
    company: str = Field(..., description="Company name")
    regimen: Optional[str] = Field(None, description="Treatment regimen")
    
    # Market Size
    size_of_market_25_clarivate: Optional[float] = Field(None, description="Size of market in '25 (in terms of no of pats) - Source: Clarivate report")
    size_of_market_25_forecast: Optional[float] = Field(None, description="Size of mkt in '25 from forecast model")
    pct_pats_approved_biomarker: Optional[float] = Field(None, ge=0, le=100, description="% of pats approved for biomarker")
    
    # Molecule Information
    molecule: Optional[str] = Field(None, description="Molecule name")
    molecule_type: Optional[MoleculeType] = Field(None, description="Small molecule or biologics")
    pct_25_mkt_generics: Optional[float] = Field(None, ge=0, le=100, description="% of '25 mkt being treated w generics")
    
    # Competition
    direct_competitors: Optional[str] = Field(None, description="Direct competitors (within MOA during launch)")
    indirect_competitors: Optional[str] = Field(None, description="Indirect competitors")
    mechanism_of_action: Optional[str] = Field(None, description="Mechanism of action")
    
    # Administration & Launch
    route_of_administration: Optional[RouteOfAdministration] = Field(None, description="Route of Administration")
    launch_date: Optional[date] = Field(None, description="Launch date")
    line: Optional[str] = Field(None, description="Line of therapy")
    
    # Biomarker & Trial
    biomarker_sub_segment: Optional[str] = Field(None, description="Biomarker/Sub segment")
    trial: Optional[str] = Field(None, description="Trial information")
    warnings_bb: Optional[str] = Field(None, description="Warnings (BB)")
    rems_or_similar: Optional[str] = Field(None, description="REMS or similar regulatory control")
    
    # Market Data
    new_patient_share_data_available: Optional[bool] = Field(None, description="New patient share data available since launch (Y/N)")
    data_source: Optional[str] = Field(None, description="Source: APLD/Chart Audit/MR/FC")
    
    # Payer Mix
    commercial_payer_mix: Optional[float] = Field(None, ge=0, le=100, description="Commercial payer mix %")
    medicare_payer_mix: Optional[float] = Field(None, ge=0, le=100, description="Medicare payer mix %")
    medicaid_payer_mix: Optional[float] = Field(None, ge=0, le=100, description="Medicaid payer mix %")
    others_payer_mix: Optional[float] = Field(None, ge=0, le=100, description="Others payer mix %")
    
    # Access Restrictions
    access_restrictions_jun23: Optional[str] = Field(None, description="Access restrictions-Jun'23")
    access_restrictions_dec23: Optional[str] = Field(None, description="Access restrictions-Dec'23")
    access_restrictions_jun24: Optional[str] = Field(None, description="Access restrictions-Jun'24")
    access_restrictions_dec24: Optional[str] = Field(None, description="Access restrictions-Dec'24")
    access_restrictions_jun25: Optional[str] = Field(None, description="Access restrictions-Jun'25")
    
    # Dosing Information
    dosing_frequency: Optional[str] = Field(None, description="Dosing frequency")
    duration: Optional[str] = Field(None, description="Duration (no of cycles/until progression)")
    dosing_strength: Optional[str] = Field(None, description="Dosing strength")
    dosing: Optional[str] = Field(None, description="Dosing details")
    
    # Efficacy & Safety
    efficacy_safety: Optional[str] = Field(None, description="Efficacy/safety information")
    efficacy_ranking: Optional[int] = Field(None, ge=1, le=10, description="Efficacy Ranking (1-10)")
    safety_ranking: Optional[int] = Field(None, ge=1, le=10, description="Safety Ranking (1-10)")
    
    # Sales Data
    usa_net_sales_fy24: Optional[float] = Field(None, description="USA Net sales by Brand (recent FY'24)")
    ww_net_sales_fy24: Optional[float] = Field(None, description="WW Net sales by Brand (recent FY'24)")
    
    # Launch specific (original fields)
    launch_type: Optional[LaunchType] = Field(None, description="Type of launch: soft or full")
    market_readiness: Optional[bool] = Field(None, description="Is market ready for launch")
    qa_status: Optional[bool] = Field(None, description="QA testing completed and passed")
    monitoring_in_place: Optional[bool] = Field(None, description="Monitoring and alerting configured")
    stakeholder_approval: Optional[bool] = Field(None, description="All stakeholders approved")
    target_launch_date: Optional[date] = Field(None, description="Planned launch date")
    rollout_percentage: Optional[float] = Field(None, ge=0, le=100, description="Percentage of users for soft launch")
    rollback_plan: Optional[bool] = Field(None, description="Rollback plan documented")
    performance_benchmarks: Optional[bool] = Field(None, description="Performance benchmarks met")
    security_review: Optional[bool] = Field(None, description="Security review completed")
    documentation_complete: Optional[bool] = Field(None, description="User and technical docs complete")
    additional_notes: Optional[str] = Field(None, description="Any additional context")

    class Config:
        json_schema_extra = {
            "example": {
                "therapy_area": "Oncology",
                "indication": "Non-Small Cell Lung Cancer",
                "brand": "Example Drug",
                "company": "Example Pharma",
                "molecule": "ExampleMab",
                "molecule_type": "biologics",
                "mechanism_of_action": "PD-L1 inhibitor",
                "launch_date": "2024-01-15",
                "launch_type": "soft_launch",
                "market_readiness": True
            }
        }
    """Request model for Launch criteria"""
    
    project_name: str = Field(..., description="Name of the project to launch")
    launch_type: LaunchType = Field(..., description="Type of launch: soft or full")
    market_readiness: bool = Field(..., description="Is market ready for launch")
    qa_status: bool = Field(..., description="QA testing completed and passed")
    monitoring_in_place: bool = Field(..., description="Monitoring and alerting configured")
    stakeholder_approval: bool = Field(..., description="All stakeholders approved")
    target_launch_date: Optional[date] = Field(None, description="Planned launch date")
    rollout_percentage: Optional[float] = Field(None, ge=0, le=100, description="Percentage of users for soft launch")
    rollback_plan: Optional[bool] = Field(None, description="Rollback plan documented")
    performance_benchmarks: Optional[bool] = Field(None, description="Performance benchmarks met")
    security_review: Optional[bool] = Field(None, description="Security review completed")
    documentation_complete: Optional[bool] = Field(None, description="User and technical docs complete")
    additional_notes: Optional[str] = Field(None, description="Any additional context")

    class Config:
        json_schema_extra = {
            "example": {
                "project_name": "New Feature X",
                "launch_type": "soft_launch",
                "market_readiness": True,
                "qa_status": True,
                "monitoring_in_place": True,
                "stakeholder_approval": True,
                "target_launch_date": "2025-12-01",
                "rollout_percentage": 10.0,
                "rollback_plan": True,
                "performance_benchmarks": True,
                "security_review": True
            }
        }


class LOEResponse(BaseModel):
    """Response model for LOE calculation"""
    
    request_id: str
    project_name: str
    estimated_hours: float
    confidence_level: float = Field(..., ge=0, le=1, description="Confidence in estimate (0-1)")
    similar_analogs: List[str] = Field(default=[], description="Similar projects used for estimation")
    breakdown: Optional[dict] = Field(None, description="Detailed breakdown by phase/component")
    recommendations: Optional[List[str]] = Field(default=[], description="Recommendations based on criteria")


class LaunchResponse(BaseModel):
    """Response model for Launch readiness assessment"""
    
    request_id: str
    project_name: str
    launch_type: LaunchType
    ready_to_launch: bool
    readiness_score: float = Field(..., ge=0, le=100, description="Overall readiness score (0-100)")
    passed_criteria: List[str]
    failed_criteria: List[str]
    warnings: Optional[List[str]] = Field(default=[], description="Warning messages")
    recommendations: Optional[List[str]] = Field(default=[], description="Recommendations before launch")
    estimated_launch_date: Optional[date] = None


class CriteriaValuesResponse(BaseModel):
    """Response model for criteria unique values"""
    
    criterion: str = Field(..., description="Criterion name")
    column_name: str = Field(..., description="Excel column name")
    values: List[str] = Field(..., description="List of unique values")
    count: int = Field(..., description="Number of unique values")

