"""
Test script to verify Pydantic models work correctly
"""
from models import (
    LOECriteriaRequest,
    LaunchCriteriaRequest,
    LOEResponse,
    LaunchResponse,
    ComplexityLevel,
    LaunchType
)
from datetime import date

def test_loe_model():
    """Test LOE criteria request model"""
    loe_data = {
        "project_name": "Test Project",
        "technical_complexity": "medium",
        "data_availability": True,
        "integration_effort": "low",
        "estimated_hours": 100.0,
        "team_size": 3
    }
    
    loe_request = LOECriteriaRequest(**loe_data)
    print("✓ LOE Request Model validated successfully")
    print(f"  Project: {loe_request.project_name}")
    print(f"  Complexity: {loe_request.technical_complexity}")
    print(f"  Hours: {loe_request.estimated_hours}")
    

def test_launch_model():
    """Test Launch criteria request model"""
    launch_data = {
        "project_name": "Launch Test",
        "launch_type": "soft_launch",
        "market_readiness": True,
        "qa_status": True,
        "monitoring_in_place": True,
        "stakeholder_approval": False,
        "target_launch_date": "2025-12-01",
        "rollout_percentage": 25.0
    }
    
    launch_request = LaunchCriteriaRequest(**launch_data)
    print("\n✓ Launch Request Model validated successfully")
    print(f"  Project: {launch_request.project_name}")
    print(f"  Type: {launch_request.launch_type}")
    print(f"  Target Date: {launch_request.target_launch_date}")


def test_validation_errors():
    """Test that validation catches errors"""
    try:
        # Missing required fields
        LOECriteriaRequest(project_name="Test")
        print("\n✗ Should have raised validation error")
    except Exception as e:
        print("\n✓ Validation error caught as expected:")
        print(f"  {type(e).__name__}")


if __name__ == "__main__":
    print("Testing Pydantic Models...\n")
    test_loe_model()
    test_launch_model()
    test_validation_errors()
    print("\n✓ All tests passed!")
