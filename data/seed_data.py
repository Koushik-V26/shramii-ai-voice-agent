"""Mock seed data for SHRamii AI Voice Agent assignment.

Contains:
- 3 technicians
- 10 existing customer appointments (visits) for tomorrow
- 4 waiting-list customers
- Standard service time slots

All names, phone numbers, and addresses are strictly synthetic mock data.
"""

from __future__ import annotations

from datetime import date, timedelta

TOMORROW = (date.today() + timedelta(days=1)).isoformat()

TIME_SLOTS = [
    "09:00-11:00",
    "11:00-13:00",
    "14:00-16:00",
    "16:00-18:00",
]

# 3 Technicians (each can hold at most 1 visit per slot_date + slot_time)
TECHNICIANS = [
    {
        "technician_id": "TECH-01",
        "name": "Rajesh Kumar",
        "phone": "+91-90000-00101",
        "skills": "AC,Refrigerator,Microwave",
        "service_zone": "South Delhi",
        "is_active": True,
    },
    {
        "technician_id": "TECH-02",
        "name": "Vikram Singh",
        "phone": "+91-90000-00102",
        "skills": "Washing Machine,AC,Geyser",
        "service_zone": "Central Delhi",
        "is_active": True,
    },
    {
        "technician_id": "TECH-03",
        "name": "Amit Sharma",
        "phone": "+91-90000-00103",
        "skills": "Refrigerator,Washing Machine,RO Purifier",
        "service_zone": "East Delhi",
        "is_active": True,
    },
]

# 10 customers with existing scheduled visits for tomorrow
# Notice slot 11:00-13:00 has ALL 3 technicians booked -> demonstrates a FULL slot!
# Slot 09:00-11:00: 3/3 booked
# Slot 11:00-13:00: 3/3 booked  <-- FULL slot used in Test Case 5
# Slot 14:00-16:00: 2/3 booked  <-- TECH-03 available
# Slot 16:00-18:00: 2/3 booked  <-- TECH-01 available
INITIAL_BOOKINGS = [
    {
        "customer_id": "CUST-01",
        "name": "Ananya Verma",
        "phone": "+91-98000-10001",
        "address": "H-12, Saket Block B",
        "landmark": "Near Saket Metro Gate 2",
        "preferred_language": "en",
        "visit_id": "VIS-01",
        "appliance": "AC",
        "problem": "Low cooling issue",
        "technician_id": "TECH-01",
        "slot_time": "09:00-11:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-02",
        "name": "Rohan Malhotra",
        "phone": "+91-98000-10002",
        "address": "A-45, Lajpat Nagar II",
        "landmark": "Opposite Central Market",
        "preferred_language": "hinglish",
        "visit_id": "VIS-02",
        "appliance": "Washing Machine",
        "problem": "Spin cycle noise",
        "technician_id": "TECH-02",
        "slot_time": "09:00-11:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-03",
        "name": "Priya Nair",
        "phone": "+91-98000-10003",
        "address": "C-8, Mayur Vihar Phase 1",
        "landmark": "Near Jeevan Anmol Hospital",
        "preferred_language": "en",
        "visit_id": "VIS-03",
        "appliance": "Refrigerator",
        "problem": "Freezer frost build-up",
        "technician_id": "TECH-03",
        "slot_time": "09:00-11:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-04",
        "name": "Suresh Yadav",
        "phone": "+91-98000-10004",
        "address": "D-22, Malviya Nagar",
        "landmark": "Near Shivalik Park",
        "preferred_language": "hi",
        "visit_id": "VIS-04",
        "appliance": "AC",
        "problem": "Water dripping indoors",
        "technician_id": "TECH-01",
        "slot_time": "11:00-13:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-05",
        "name": "Neha Kapoor",
        "phone": "+91-98000-10005",
        "address": "B-17, Karol Bagh",
        "landmark": "Beside Ajmal Khan Park",
        "preferred_language": "en",
        "visit_id": "VIS-05",
        "appliance": "Washing Machine",
        "problem": "Door lock stuck",
        "technician_id": "TECH-02",
        "slot_time": "11:00-13:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-06",
        "name": "Arjun Mehta",
        "phone": "+91-98000-10006",
        "address": "F-5, Preet Vihar",
        "landmark": "Near Preet Vihar Metro",
        "preferred_language": "hinglish",
        "visit_id": "VIS-06",
        "appliance": "RO Purifier",
        "problem": "Slow water flow",
        "technician_id": "TECH-03",
        "slot_time": "11:00-13:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-07",
        "name": "Kavita Joshi",
        "phone": "+91-98000-10007",
        "address": "E-31, Greater Kailash 1",
        "landmark": "Near M-Block Market",
        "preferred_language": "en",
        "visit_id": "VIS-07",
        "appliance": "Microwave",
        "problem": "Not heating food",
        "technician_id": "TECH-01",
        "slot_time": "14:00-16:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-08",
        "name": "Deepak Gupta",
        "phone": "+91-98000-10008",
        "address": "G-9, Patel Nagar",
        "landmark": "Near West Patel Nagar Bus Stop",
        "preferred_language": "hi",
        "visit_id": "VIS-08",
        "appliance": "Geyser",
        "problem": "Water not getting hot",
        "technician_id": "TECH-02",
        "slot_time": "14:00-16:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-09",
        "name": "Meera Iyer",
        "phone": "+91-98000-10009",
        "address": "K-14, Connaught Place Outer",
        "landmark": "Near Janpath Crossing",
        "preferred_language": "en",
        "visit_id": "VIS-09",
        "appliance": "AC",
        "problem": "Remote sensor unresponsive",
        "technician_id": "TECH-02",
        "slot_time": "16:00-18:00",
        "status": "scheduled",
    },
    {
        "customer_id": "CUST-10",
        "name": "Farhan Siddiqui",
        "phone": "+91-98000-10010",
        "address": "J-6, Laxmi Nagar",
        "landmark": "Near V3S Mall",
        "preferred_language": "hinglish",
        "visit_id": "VIS-10",
        "appliance": "Refrigerator",
        "problem": "Cooling light blinking",
        "technician_id": "TECH-03",
        "slot_time": "16:00-18:00",
        "status": "scheduled",
    },
]

# 4 Waiting-list customers ready to backfill freed slots
WAITING_LIST = [
    {
        "wait_id": "WAIT-01",
        "customer_id": "CUST-W1",
        "name": "Ritika Jain",
        "phone": "+91-98000-20001",
        "address": "M-2, Kalkaji",
        "landmark": "Near Deshbandhu College",
        "preferred_language": "en",
        "appliance": "AC",
        "problem": "Gas pressure check needed",
        "preferred_slot": "09:00-11:00",
        "priority": 1,
        "status": "waiting",
    },
    {
        "wait_id": "WAIT-02",
        "customer_id": "CUST-W2",
        "name": "Manish Tiwari",
        "phone": "+91-98000-20002",
        "address": "N-19, Rajinder Nagar",
        "landmark": "Near Shankar Road",
        "preferred_language": "hi",
        "appliance": "Washing Machine",
        "problem": "Drain pipe blockage",
        "preferred_slot": "11:00-13:00",
        "priority": 2,
        "status": "waiting",
    },
    {
        "wait_id": "WAIT-03",
        "customer_id": "CUST-W3",
        "name": "Sneha Roy",
        "phone": "+91-98000-20003",
        "address": "P-7, Patparganj",
        "landmark": "Near IP Extension Metro",
        "preferred_language": "en",
        "appliance": "Refrigerator",
        "problem": "Door gasket loose",
        "preferred_slot": "14:00-16:00",
        "priority": 3,
        "status": "waiting",
    },
    {
        "wait_id": "WAIT-04",
        "customer_id": "CUST-W4",
        "name": "Harshvardhan Rao",
        "phone": "+91-98000-20004",
        "address": "Q-11, Green Park",
        "landmark": "Near Green Park Main Market",
        "preferred_language": "en",
        "appliance": "AC",
        "problem": "Annual maintenance service",
        "preferred_slot": "16:00-18:00",
        "priority": 4,
        "status": "waiting",
    },
]
