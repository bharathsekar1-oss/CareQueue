"""Explicitly labelled DEMO/TEST seed script. NEVER run in production Chennai deployment."""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from shared.bootstrap import bootstrap_system
from shared.cache import cache_invalidate_prefix
from shared.database import get_session_factory
from shared.models import (
    Department,
    Doctor,
    DoctorAvailabilityStatus,
    DoctorDepartment,
    FacilityType,
    Hospital,
    OnboardingState,
    Patient,
    RoleName,
    User,
)
from shared.security import ensure_roles_seeded, hash_password

# 22 Chennai healthcare facilities:
# - 14 verified, publicly identifiable Chennai hospitals with verified addresses, localities, pincodes, and coordinates.
# - 8 clearly fictional synthetic demo clinics/hospitals for localities where verification was not performed.
# In DEMO MODE, queue metrics and doctor schedules are simulated for demonstration and clearly labeled.
DEMO_CHENNAI_FACILITIES: list[dict] = [
    {
        "slug": "apollo-hospitals-greams-road",
        "name": "Apollo Hospitals, Greams Road",
        "name_ta": "அப்பல்லோ மருத்துவமனை, கிரீம்ஸ் சாலை",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0631,
        "longitude": 80.2518,
        "address_text": "21, Greams Lane, Off Greams Road, Thousand Lights, Chennai 600006",
        "locality": "Greams Road",
        "pincode": "600006",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "orthopedics", "emergency"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 3),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 18.0, 2),
            ("Neurology", "நரம்பியல்", "NEU", 16.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 15.0, 2),
            ("Emergency", "அவசர சிகிச்சை", "EMG", 8.0, 3),
        ],
    },
    {
        "slug": "fortis-malar-hospital-adyar",
        "name": "Fortis Malar Hospital, Adyar",
        "name_ta": "ஃபோர்டிஸ் மலர் மருத்துவமனை, அடையாறு",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0100,
        "longitude": 80.2589,
        "address_text": "No. 52, 1st Main Road, Gandhi Nagar, Adyar, Chennai 600020",
        "locality": "Adyar",
        "pincode": "600020",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "orthopedics", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 2),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 16.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 14.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 12.0, 2),
        ],
    },
    {
        "slug": "kauvery-hospital-alwarpet",
        "name": "Kauvery Hospital, Alwarpet",
        "name_ta": "காவேரி மருத்துவமனை, ஆழ்வார்பேட்டை",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0381,
        "longitude": 80.2541,
        "address_text": "No. 81, TTK Road Junction, CIT Colony, Alwarpet, Chennai 600018",
        "locality": "Alwarpet",
        "pincode": "600018",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "ent"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 3),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 15.0, 2),
            ("Neurology", "நரம்பியல்", "NEU", 16.0, 2),
            ("ENT", "காது மூக்கு தொண்டை", "ENT", 12.0, 2),
        ],
    },
    {
        "slug": "miot-international-manapakkam",
        "name": "MIOT International, Manapakkam",
        "name_ta": "மியாட் இன்டர்நேஷனல், மணப்பாக்கம்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0158,
        "longitude": 80.1763,
        "address_text": "4/112, Mount Poonamallee Road, Manapakkam, Chennai 600089",
        "locality": "Manapakkam",
        "pincode": "600089",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "orthopedics", "cardiology", "emergency"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 15.0, 3),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 18.0, 2),
            ("Emergency", "அவசர சிகிச்சை", "EMG", 8.0, 2),
        ],
    },
    {
        "slug": "mgm-healthcare-aminjikarai",
        "name": "MGM Healthcare, Aminjikarai",
        "name_ta": "எம்.ஜி.எம் ஹெல்த்கேர், அமைந்தகரை",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0677,
        "longitude": 80.2270,
        "address_text": "New No. 72, Old No. 54, Nelson Manickam Road, Aminjikarai, Chennai 600029",
        "locality": "Aminjikarai",
        "pincode": "600029",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "dermatology"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 2),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 16.0, 2),
            ("Dermatology", "தோல் மருத்துவம்", "DER", 10.0, 2),
        ],
    },
    {
        "slug": "sims-hospital-vadapalani",
        "name": "SIMS Hospital, Vadapalani",
        "name_ta": "சிம்ஸ் மருத்துவமனை, வடபழனி",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0515,
        "longitude": 80.2110,
        "address_text": "No. 1, Jawaharlal Nehru Salai (100-Feet Road), Vadapalani, Chennai 600026",
        "locality": "Vadapalani",
        "pincode": "600026",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "orthopedics", "neurology", "ent"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 15.0, 2),
            ("ENT", "காது மூக்கு தொண்டை", "ENT", 11.0, 2),
        ],
    },
    {
        "slug": "vijaya-hospital-vadapalani",
        "name": "Vijaya Hospital, Vadapalani",
        "name_ta": "விஜயா மருத்துவமனை, வடபழனி",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0496,
        "longitude": 80.2083,
        "address_text": "No. 434 & 323, Arcot Road, Vadapalani, Chennai 600026",
        "locality": "Vadapalani",
        "pincode": "600026",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 3),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 16.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 12.0, 2),
        ],
    },
    {
        "slug": "dr-mehtas-hospitals-chetpet",
        "name": "Dr. Mehta's Hospitals, Chetpet",
        "name_ta": "டாக்டர் மேத்தா மருத்துவமனை, சேத்துப்பட்டு",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0729,
        "longitude": 80.2458,
        "address_text": "No. 2/1, McNichols Road, 3rd Lane, Chetpet, Chennai 600031",
        "locality": "Chetpet",
        "pincode": "600031",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "pediatrics", "dermatology", "ent"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 12.0, 2),
            ("Dermatology", "தோல் மருத்துவம்", "DER", 10.0, 1),
        ],
    },
    {
        "slug": "rajiv-gandhi-govt-general-hospital-park-town",
        "name": "Rajiv Gandhi Government General Hospital, Park Town",
        "name_ta": "ராஜீவ் காந்தி அரசு பொது மருத்துவமனை, பார்க் டவுன்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0814,
        "longitude": 80.2772,
        "address_text": "Poonamallee High Road, Park Town, Chennai 600003",
        "locality": "Park Town",
        "pincode": "600003",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "government",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "orthopedics", "emergency"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 9.0, 4),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 14.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 12.0, 3),
            ("Emergency", "அவசர சிகிச்சை", "EMG", 7.0, 4),
        ],
    },
    {
        "slug": "govt-kilpauk-medical-college-hospital",
        "name": "Government Kilpauk Medical College Hospital, Kilpauk",
        "name_ta": "அரசு கீழ்ப்பாக்கம் மருத்துவக் கல்லூரி மருத்துவமனை",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0800,
        "longitude": 80.2408,
        "address_text": "822, EVR Periyar Salai (Poonamallee High Road), Kilpauk, Chennai 600010",
        "locality": "Kilpauk",
        "pincode": "600010",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "government",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "dermatology", "ent", "emergency"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 3),
            ("Dermatology", "தோல் மருத்துவம்", "DER", 10.0, 2),
            ("ENT", "காது மூக்கு தொண்டை", "ENT", 11.0, 2),
        ],
    },
    {
        "slug": "sri-ramachandra-medical-centre-porur",
        "name": "Sri Ramachandra Medical Centre, Porur",
        "name_ta": "ஸ்ரீ ராமச்சந்திரா மருத்துவ மையம், போரூர்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0378,
        "longitude": 80.1446,
        "address_text": "No. 1, Ramachandra Nagar, Porur, Chennai 600116",
        "locality": "Porur",
        "pincode": "600116",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 3),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 15.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 12.0, 2),
        ],
    },
    {
        "slug": "sundaram-medical-foundation-anna-nagar",
        "name": "Sundaram Medical Foundation, Anna Nagar",
        "name_ta": "சுந்தரம் மருத்துவ அறக்கட்டளை, அண்ணா நகர்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0820,
        "longitude": 80.2070,
        "address_text": "9C, 4th Avenue, Shanthi Colony, Anna Nagar, Chennai 600040",
        "locality": "Anna Nagar",
        "pincode": "600040",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "pediatrics", "orthopedics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 3),
            ("Orthopaedics", "எலும்பியல்", "ORT", 14.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 11.0, 2),
        ],
    },
    {
        "slug": "gleneagles-hospital-perumbakkam",
        "name": "Gleneagles Hospital, Perumbakkam",
        "name_ta": "கிளெனீகிள்ஸ் மருத்துவமனை, பெரும்பாக்கம்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.8990,
        "longitude": 80.2056,
        "address_text": "No. 439, Cheran Nagar, Sholinganallur-Medavakkam Road, Perumbakkam, Chennai 600100",
        "locality": "Sholinganallur",
        "pincode": "600100",
        "phone": None,
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "neurology", "emergency"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 2),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 16.0, 2),
            ("Neurology", "நரம்பியல்", "NEU", 15.0, 2),
        ],
    },
    {
        "slug": "sankara-nethralaya-nungambakkam",
        "name": "Sankara Nethralaya, Nungambakkam",
        "name_ta": "சங்கர நேத்ராலயா, நுங்கம்பாக்கம்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.DISCOVERED.value,
        "latitude": 13.0645,
        "longitude": 80.2523,
        "address_text": "No. 41 (Old No. 18), College Road, Nungambakkam, Chennai 600006",
        "locality": "Nungambakkam",
        "pincode": "600006",
        "phone": None,
        "opening_hours_raw": "Mo-Sa 08:00-18:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "official_public_directory",
        "verification_status": "verified",
        "is_demo": True,
        "specialties": ["ophthalmology"],
        "departments": [],
    },
    # Clearly fictional synthetic demo facilities for additional Chennai localities
    {
        "slug": "carequeue-demo-hospital-velachery",
        "name": "CareQueue Demo Hospital – Velachery",
        "name_ta": "கேர்கியூ டெமோ மருத்துவமனை – வேளச்சேரி",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9815,
        "longitude": 80.2180,
        "address_text": "45 Velachery Bypass Rd, Vijayanagar, Velachery, Chennai 600042 (Demo)",
        "locality": "Velachery",
        "pincode": "600042",
        "phone": "+91-44-0000-0101 (Demo)",
        "opening_hours_raw": "Mo-Su 07:00-22:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "orthopedics", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 3),
            ("Orthopaedics", "எலும்பியல்", "ORT", 15.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 10.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-velachery",
        "name": "CareQueue Demo Clinic – Velachery South",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – வேளச்சேரி",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9722,
        "longitude": 80.2209,
        "address_text": "18 100 Feet Bypass Rd, Velachery, Chennai 600042 (Demo)",
        "locality": "Velachery",
        "pincode": "600042",
        "phone": "+91-44-0000-0102 (Demo)",
        "opening_hours_raw": "Mo-Sa 08:30-20:30",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "dermatology"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
            ("Dermatology", "தோல் மருத்துவம்", "DER", 12.0, 1),
        ],
    },
    {
        "slug": "carequeue-demo-hospital-tambaram",
        "name": "CareQueue Demo Hospital – Tambaram",
        "name_ta": "கேர்கியூ டெமோ மருத்துவமனை – தாம்பரம்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9249,
        "longitude": 80.1000,
        "address_text": "210 GST Road, Tambaram West, Chennai 600045 (Demo)",
        "locality": "Tambaram",
        "pincode": "600045",
        "phone": "+91-44-0000-0103 (Demo)",
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "government",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "emergency", "obstetrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 3),
            ("Emergency", "அவசர சிகிச்சை", "EMG", 8.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-hospital-guindy",
        "name": "CareQueue Demo Hospital – Guindy",
        "name_ta": "கேர்கியூ டெமோ மருத்துவமனை – கிண்டி",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0067,
        "longitude": 80.2206,
        "address_text": "78 Anna Salai, Guindy Industrial Estate, Guindy, Chennai 600032 (Demo)",
        "locality": "Guindy",
        "pincode": "600032",
        "phone": "+91-44-0000-0105 (Demo)",
        "opening_hours_raw": "Mo-Su 06:00-23:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "cardiology", "orthopedics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 12.0, 2),
            ("Cardiology", "இதய மருத்துவம்", "CAR", 18.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-tnagar",
        "name": "CareQueue Demo Clinic – T. Nagar",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – தி. நகர்",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0418,
        "longitude": 80.2341,
        "address_text": "55 North Usman Rd, T. Nagar, Chennai 600017 (Demo)",
        "locality": "T. Nagar",
        "pincode": "600017",
        "phone": "+91-44-0000-0112 (Demo)",
        "opening_hours_raw": "Mo-Sa 08:30-20:30",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "ent"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
            ("ENT", "காது மூக்கு தொண்டை", "ENT", 12.0, 1),
        ],
    },
    {
        "slug": "carequeue-demo-hospital-chromepet",
        "name": "CareQueue Demo Hospital – Chromepet",
        "name_ta": "கேர்கியூ டெமோ மருத்துவமனை – குரோம்பேட்டை",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9516,
        "longitude": 80.1462,
        "address_text": "114 GST Road, Chromepet, Chennai 600044 (Demo)",
        "locality": "Chromepet",
        "pincode": "600044",
        "phone": "+91-44-0000-0115 (Demo)",
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 2),
            ("Paediatrics", "குழந்தை மருத்துவம்", "PED", 12.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-hospital-omr-navallur",
        "name": "CareQueue Demo Hospital – OMR Navallur",
        "name_ta": "கேர்கியூ டெமோ மருத்துவமனை – ஓ.எம்.ஆர் நாவலூர்",
        "facility_type": FacilityType.HOSPITAL.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.8459,
        "longitude": 80.2265,
        "address_text": "350 Rajiv Gandhi Salai (OMR), Navallur, Chennai 600130 (Demo)",
        "locality": "OMR",
        "pincode": "600130",
        "phone": "+91-44-0000-0118 (Demo)",
        "opening_hours_raw": "Mo-Su 00:00-24:00",
        "emergency_tag": "yes",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "orthopedics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 11.0, 2),
            ("Orthopaedics", "எலும்பியல்", "ORT", 14.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-omr",
        "name": "CareQueue Demo Clinic – OMR Thoraipakkam",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – ஓ.எம்.ஆர்",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9369,
        "longitude": 80.2367,
        "address_text": "204 Old Mahabalipuram Rd, Thoraipakkam, OMR, Chennai 600097 (Demo)",
        "locality": "OMR",
        "pincode": "600097",
        "phone": "+91-44-0000-0119 (Demo)",
        "opening_hours_raw": "Mo-Sa 08:00-21:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "dermatology"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
            ("Dermatology", "தோல் மருத்துவம்", "DER", 12.0, 1),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-tambaram",
        "name": "CareQueue Demo Clinic – Tambaram East",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – தாம்பரம் கிழக்கு",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 12.9278,
        "longitude": 80.1292,
        "address_text": "64 Velachery Main Rd, Tambaram East, Chennai 600059 (Demo)",
        "locality": "Tambaram",
        "pincode": "600059",
        "phone": "+91-44-0000-0104 (Demo)",
        "opening_hours_raw": "Mo-Sa 09:00-21:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-anna-nagar",
        "name": "CareQueue Demo Clinic – Anna Nagar West",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – அண்ணா நகர் மேற்கு",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.ONBOARDED.value,
        "latitude": 13.0891,
        "longitude": 80.1972,
        "address_text": "44 2nd Avenue, Anna Nagar West, Chennai 600040 (Demo)",
        "locality": "Anna Nagar",
        "pincode": "600040",
        "phone": "+91-44-0000-0109 (Demo)",
        "opening_hours_raw": "Mo-Sa 08:00-21:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general", "pediatrics"],
        "departments": [
            ("General Medicine", "பொது மருத்துவம்", "GEN", 10.0, 2),
        ],
    },
    {
        "slug": "carequeue-demo-clinic-guindy",
        "name": "CareQueue Demo Clinic – Guindy",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – கிண்டி",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.DISCOVERED.value,
        "latitude": 13.0102,
        "longitude": 80.2124,
        "address_text": "12 Race Course Rd, Guindy, Chennai 600032 (Demo)",
        "locality": "Guindy",
        "pincode": "600032",
        "phone": "+91-44-0000-0106 (Demo)",
        "opening_hours_raw": "Mo-Sa 09:00-19:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general"],
        "departments": [],
    },
    {
        "slug": "carequeue-demo-clinic-mylapore",
        "name": "CareQueue Demo Clinic – Mylapore",
        "name_ta": "கேர்கியூ டெமோ கிளினிக் – மயிலாப்பூர்",
        "facility_type": FacilityType.CLINIC.value,
        "onboarding_state": OnboardingState.DISCOVERED.value,
        "latitude": 13.0368,
        "longitude": 80.2676,
        "address_text": "16 Luz Church Rd, Mylapore, Chennai 600004 (Demo)",
        "locality": "Mylapore",
        "pincode": "600004",
        "phone": "+91-44-0000-0121 (Demo)",
        "opening_hours_raw": "Mo-Sa 08:00-20:00",
        "emergency_tag": "no",
        "operator_type": "private",
        "data_source": "synthetic_demo",
        "verification_status": "unverified",
        "is_demo": True,
        "specialties": ["general"],
        "departments": [],
    },
]

DEMO_DOCTOR_NAMES = [
    "Dr. Arjun Sundaram",
    "Dr. Priya Venkatesh",
    "Dr. Karthik Subramanian",
    "Dr. Meenakshi Narayanan",
    "Dr. Vigneshwaran R",
    "Dr. Ananya Krishnan",
]


REQUIRED_DEMO_PASSWORD_ENV_VARS = (
    "DEMO_SHARED_DOCTOR_PASSWORD",
    "DEMO_HOSPITAL_ADMIN_PASSWORD",
    "DEMO_PRIMARY_DOCTOR_PASSWORD",
    "DEMO_RECEPTIONIST_PASSWORD",
    "DEMO_PATIENT_PASSWORD",
)


def _load_demo_passwords() -> dict[str, str]:
    """Load required demo account passwords from environment variables without defaults."""
    missing = [
        var_name
        for var_name in REQUIRED_DEMO_PASSWORD_ENV_VARS
        if not (os.getenv(var_name) or "").strip()
    ]
    if missing:
        raise RuntimeError(
            "Missing required demo password environment variable(s): "
            f"{', '.join(missing)}. "
            "Configure all required variables before running the demo seed."
        )
    return {var_name: os.environ[var_name] for var_name in REQUIRED_DEMO_PASSWORD_ENV_VARS}


async def seed_demo_environment() -> dict[str, str | int]:
    demo_passwords = _load_demo_passwords()
    factory = get_session_factory()
    async with factory() as db:
        await bootstrap_system(db)
        roles = await ensure_roles_seeded(db)
        demo_doctor_pwd_hash = hash_password(demo_passwords["DEMO_SHARED_DOCTOR_PASSWORD"])

        pilot_hospital: Hospital | None = None
        pilot_dept: Department | None = None
        created_count = 0

        for idx, spec in enumerate(DEMO_CHENNAI_FACILITIES):
            hospital = (await db.execute(select(Hospital).where(Hospital.slug == spec["slug"]))).scalar_one_or_none()
            if hospital is None:
                hospital = Hospital(
                    id=uuid.uuid4(),
                    name=spec["name"],
                    name_ta=spec["name_ta"],
                    slug=spec["slug"],
                    region_id="chennai",
                    facility_type=spec["facility_type"],
                    onboarding_state=spec["onboarding_state"],
                    latitude=spec["latitude"],
                    longitude=spec["longitude"],
                    address_text=spec["address_text"],
                    locality=spec["locality"],
                    pincode=spec["pincode"],
                    phone=spec["phone"],
                    opening_hours_raw=spec["opening_hours_raw"],
                    emergency_tag=spec["emergency_tag"],
                    operator_type=spec["operator_type"],
                    specialties=spec["specialties"],
                    data_source=spec["data_source"],
                    verification_status=spec["verification_status"],
                    is_demo=spec["is_demo"],
                    raw_tags={
                        "is_demo": spec["is_demo"],
                        "demo_label": "DEMO MODE" if spec["verification_status"] == "verified" else "DEMO DATA",
                        "data_source": spec["data_source"],
                        "verification_status": spec["verification_status"],
                    },
                )
                db.add(hospital)
                await db.flush()
                created_count += 1
            else:
                hospital.name = spec["name"]
                hospital.name_ta = spec["name_ta"]
                hospital.address_text = spec["address_text"]
                hospital.locality = spec["locality"]
                hospital.pincode = spec["pincode"]
                hospital.phone = spec["phone"]
                hospital.latitude = spec["latitude"]
                hospital.longitude = spec["longitude"]
                hospital.data_source = spec["data_source"]
                hospital.verification_status = spec["verification_status"]
                hospital.is_demo = spec["is_demo"]
                tags = dict(hospital.raw_tags or {})
                tags["is_demo"] = spec["is_demo"]
                tags["demo_label"] = "DEMO MODE" if spec["verification_status"] == "verified" else "DEMO DATA"
                tags["data_source"] = spec["data_source"]
                tags["verification_status"] = spec["verification_status"]
                hospital.raw_tags = tags

            if idx == 0:
                pilot_hospital = hospital

            first_dept: Department | None = None
            for d_idx, (d_name, d_name_ta, code, avg_min, max_docs) in enumerate(spec.get("departments", [])):
                dept = (
                    await db.execute(
                        select(Department).where(Department.hospital_id == hospital.id, Department.code == code)
                    )
                ).scalar_one_or_none()
                if dept is None:
                    dept = Department(
                        hospital_id=hospital.id,
                        name=d_name,
                        name_ta=d_name_ta,
                        code=code,
                        avg_consultation_minutes=avg_min,
                        max_concurrent_doctors=max_docs,
                    )
                    db.add(dept)
                    await db.flush()
                if first_dept is None:
                    first_dept = dept
                if idx == 0 and pilot_dept is None:
                    pilot_dept = dept

                # Seed a simulated doctor per department for ONBOARDED facilities (skip pilot idx=0 GEN which gets primary demo doctor below)
                if spec["onboarding_state"] == OnboardingState.ONBOARDED.value and not (idx == 0 and d_idx == 0):
                    doc_email = f"doctor.{spec['slug']}.{code.lower()}@demo.carequeue.local"
                    u = (await db.execute(select(User).where(User.email == doc_email))).scalar_one_or_none()
                    if u is None:
                        doc_name = DEMO_DOCTOR_NAMES[(idx + d_idx) % len(DEMO_DOCTOR_NAMES)]
                        u = User(
                            email=doc_email,
                            password_hash=demo_doctor_pwd_hash,
                            full_name=f"{doc_name} (Demo)",
                            role_id=roles[RoleName.DOCTOR.value].id,
                            hospital_id=hospital.id,
                            consent_accepted_at=datetime.now(timezone.utc),
                        )
                        db.add(u)
                        await db.flush()
                        doc = Doctor(
                            user_id=u.id,
                            hospital_id=hospital.id,
                            registration_number=f"TNMC-DEMO-{2000 + idx * 10 + d_idx}",
                            specialization=d_name,
                            is_available=True,
                            availability_status=DoctorAvailabilityStatus.AVAILABLE.value,
                            avg_consultation_minutes=avg_min,
                        )
                        db.add(doc)
                        await db.flush()
                        db.add(DoctorDepartment(doctor_id=doc.id, department_id=dept.id, is_primary=True))

        assert pilot_hospital is not None and pilot_dept is not None

        staff_specs = [
            ("hospadmin@demo.carequeue.local", demo_passwords["DEMO_HOSPITAL_ADMIN_PASSWORD"], "Dr. Kavitha Raman (Demo Admin)", RoleName.HOSPITAL_ADMIN.value, pilot_hospital.id),
            ("doctor@demo.carequeue.local", demo_passwords["DEMO_PRIMARY_DOCTOR_PASSWORD"], "Dr. Arjun Sundaram (Demo)", RoleName.DOCTOR.value, pilot_hospital.id),
            ("reception@demo.carequeue.local", demo_passwords["DEMO_RECEPTIONIST_PASSWORD"], "Meenakshi N (Demo Reception)", RoleName.RECEPTIONIST.value, pilot_hospital.id),
            ("patient@demo.carequeue.local", demo_passwords["DEMO_PATIENT_PASSWORD"], "Karthik Demo Patient", RoleName.PATIENT.value, None),
        ]
        for email, pwd, full_name, role_name, hosp_id in staff_specs:
            u = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if u is None:
                u = User(
                    email=email,
                    password_hash=hash_password(pwd),
                    full_name=full_name,
                    role_id=roles[role_name].id,
                    hospital_id=hosp_id,
                    home_locality="Adyar" if role_name == RoleName.PATIENT.value else None,
                    consent_accepted_at=datetime.now(timezone.utc),
                )
                db.add(u)
                await db.flush()
                if role_name == RoleName.DOCTOR.value:
                    doc = Doctor(
                        user_id=u.id,
                        hospital_id=pilot_hospital.id,
                        registration_number="TNMC-DEMO-1024",
                        specialization="General Medicine",
                        is_available=True,
                        availability_status=DoctorAvailabilityStatus.AVAILABLE.value,
                    )
                    db.add(doc)
                    await db.flush()
                    db.add(DoctorDepartment(doctor_id=doc.id, department_id=pilot_dept.id, is_primary=True))
                elif role_name == RoleName.PATIENT.value:
                    db.add(
                        Patient(
                            user_id=u.id,
                            patient_code=f"CQ-{str(u.id)[:8].upper()}",
                            full_name=full_name,
                            preferred_language="en",
                        )
                    )

        await db.commit()
        await cache_invalidate_prefix("hospitals:")
        await cache_invalidate_prefix("hospital:ops:")
        return {
            "hospital_id": str(pilot_hospital.id),
            "general_dept_id": str(pilot_dept.id),
            "total_demo_facilities": len(DEMO_CHENNAI_FACILITIES),
            "newly_created": created_count,
        }


if __name__ == "__main__":
    try:
        info = asyncio.run(seed_demo_environment())
        print("Seeded demo environment:", info)
    except RuntimeError as exc:
        print(f"Demo seed configuration error: {exc}", file=sys.stderr)
        raise SystemExit(1)
