from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class StaffProfileCreate(BaseModel):
    profile_category: str = Field(pattern="^(employee|intern)$")
    full_name: str = Field(min_length=2, max_length=200)
    mobile_number: str = Field(min_length=6, max_length=40)
    email: EmailStr
    address: Optional[str] = Field(default=None, max_length=600)
    college_university: Optional[str] = Field(default=None, max_length=255)
    department: str = Field(min_length=1, max_length=120)
    designation: str = Field(min_length=1, max_length=120)
    date_of_joining: Optional[str] = Field(default=None, max_length=20)
    monthly_salary: Optional[str] = Field(default=None, max_length=80)
    salary_stipend: Optional[str] = Field(default="", max_length=80)
    internship_start_date: Optional[str] = Field(default=None, max_length=20)
    internship_end_date: Optional[str] = Field(default=None, max_length=20)


class StaffProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    mobile_number: Optional[str] = Field(default=None, min_length=6, max_length=40)
    email: Optional[EmailStr] = None
    address: Optional[str] = Field(default=None, max_length=600)
    college_university: Optional[str] = Field(default=None, max_length=255)
    department: Optional[str] = Field(default=None, min_length=1, max_length=120)
    designation: Optional[str] = Field(default=None, min_length=1, max_length=120)
    date_of_joining: Optional[str] = Field(default=None, max_length=20)
    monthly_salary: Optional[str] = Field(default=None, max_length=80)
    salary_stipend: Optional[str] = Field(default=None, max_length=80)
    internship_start_date: Optional[str] = Field(default=None, max_length=20)
    internship_end_date: Optional[str] = Field(default=None, max_length=20)
    status: Optional[str] = Field(default=None, pattern="^(ACTIVE|DEACTIVATED)$")


class StaffDocumentOut(BaseModel):
    id: str
    original_filename: str
    content_type: Optional[str] = None
    file_size_bytes: int
    download_url: str
    created_at: datetime
