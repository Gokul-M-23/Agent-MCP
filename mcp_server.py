from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("meeting-room-booking")

ROOMS: dict[str, dict[str, Any]] = {
    "Nilgiri": {"capacity": 6, "floor": 2, "amenities": ["TV", "Whiteboard"]},
    "Kaveri": {"capacity": 4, "floor": 2, "amenities": ["Whiteboard"]},
    "Godavari": {"capacity": 10, "floor": 3, "amenities": ["Projector", "Video Conf"]},
    "Brahmaputra": {"capacity": 16, "floor": 4, "amenities": ["Projector", "Video Conf", "Mic"]},
    "Narmada": {"capacity": 2, "floor": 1, "amenities": ["Phone Booth"]},
    "Everest": {"capacity": 10, "floor": 5, "amenities": ["Phone Booth","TV", "Whiteboard","Projector", "Video Conf", "Mic"]},
}

# In-memory bookings store: booking_id -> booking record
BOOKINGS: dict[str, dict[str, Any]] = {}

WORK_START = time(9, 0)
WORK_END = time(19, 0)
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 180
MAX_ADVANCE_DAYS = 30


def _resolve_room_name(room_name: str) -> str:
    for canonical in ROOMS:
        if canonical.lower() == room_name.strip().lower():
            return canonical
    available = ", ".join(ROOMS.keys())
    raise ValueError(
        f"Room '{room_name}' does not exist. Try list_rooms to see valid rooms ({available})."
    )


def _parse_and_validate_slot(
    booking_date_str: str, start_time_str: str, end_time_str: str
) -> tuple[date, time, time]:
    try:
        booking_date = date.fromisoformat(booking_date_str.strip())
    except ValueError:
        raise ValueError(
            f"Invalid date '{booking_date_str}'. Use YYYY-MM-DD format (for example, {date.today().isoformat()})."
        )

    try:
        start_t = time.fromisoformat(start_time_str.strip())
        end_t = time.fromisoformat(end_time_str.strip())
    except ValueError:
        raise ValueError(
            "Invalid time format. Use 24-hour HH:MM format in 30-minute steps (for example, 10:00 and 11:30)."
        )

    now = datetime.now()
    today = now.date()

    # Rule: Monday to Friday only
    if booking_date.weekday() >= 5:
        raise ValueError(
            f"{booking_date.isoformat()} is a weekend. Bookings are allowed Monday to Friday only. "
            "Ask the employee for a weekday date."
        )

    # Rule: Future, at most 30 days after TODAY
    max_date = today + timedelta(days=MAX_ADVANCE_DAYS)
    if booking_date > max_date:
        raise ValueError(
            f"{booking_date.isoformat()} is more than {MAX_ADVANCE_DAYS} days away. "
            f"Choose a date on or before {max_date.isoformat()}."
        )

    start_dt = datetime.combine(booking_date, start_t)
    if start_dt <= now:
        raise ValueError(
            f"{booking_date.isoformat()} {start_t.strftime('%H:%M')} is in the past. "
            "Choose a future date and time."
        )

    # Rule: 30-minute steps
    if start_t.minute not in (0, 30) or start_t.second != 0:
        raise ValueError(
            f"Start time {start_t.strftime('%H:%M')} must be on a 30-minute step (:00 or :30)."
        )
    if end_t.minute not in (0, 30) or end_t.second != 0:
        raise ValueError(
            f"End time {end_t.strftime('%H:%M')} must be on a 30-minute step (:00 or :30)."
        )

    # Rule: 09:00 to 19:00 only
    if start_t < WORK_START or end_t > WORK_END:
        raise ValueError(
            "Bookings are allowed between 09:00 and 19:00 only. "
            "Choose a time window within 09:00–19:00."
        )

    # Rule: Duration between 30 minutes and 3 hours
    duration_minutes = int(
        (datetime.combine(booking_date, end_t) - start_dt).total_seconds() // 60
    )
    if duration_minutes < MIN_DURATION_MINUTES:
        raise ValueError(
            "Booking must last at least 30 minutes and end_time must be after start_time."
        )
    if duration_minutes > MAX_DURATION_MINUTES:
        raise ValueError(
            f"Duration is {duration_minutes} minutes, which exceeds the 3-hour (180-minute) maximum. "
            "Shorten the meeting or split it into separate bookings."
        )

    return booking_date, start_t, end_t


def _overlaps(s1: time, e1: time, s2: time, e2: time) -> bool:
    # Back-to-back is allowed: e.g. 10:00-11:00 does not overlap 11:00-12:00
    return s1 < e2 and s2 < e1


def _find_conflicts(
    room_name: str, booking_date: date, start_t: time, end_t: time
) -> list[dict[str, Any]]:
    date_iso = booking_date.isoformat()
    conflicts = []
    for b in BOOKINGS.values():
        if b["room_name"] == room_name and b["date"] == date_iso:
            b_start = time.fromisoformat(b["start_time"])
            b_end = time.fromisoformat(b["end_time"])
            if _overlaps(start_t, end_t, b_start, b_end):
                conflicts.append(b)
    return conflicts


@mcp.tool()
def list_rooms() -> list[dict[str, Any]]:
    """List all meeting rooms with their capacity, floor, and amenities."""
    return [{"room_name": name, **info} for name, info in ROOMS.items()]


@mcp.tool()
def check_availability(
    room_name: str,
    booking_date: str,
    start_time: str,
    end_time: str,
    attendees: int,
) -> dict[str, Any]:
    """
    Check if a specific room is available and large enough for a given date, time, and attendee count.
    booking_date: YYYY-MM-DD, start_time/end_time: HH:MM (24h).
    """
    canonical_room = _resolve_room_name(room_name)
    b_date, start_t, end_t = _parse_and_validate_slot(booking_date, start_time, end_time)

    if attendees < 1:
        raise ValueError("Attendees must be at least 1.")

    capacity = ROOMS[canonical_room]["capacity"]
    if attendees > capacity:
        raise ValueError(
            f"{canonical_room} holds at most {capacity} people, which is too small for {attendees} attendees. "
            "Try find_available_rooms for a larger room."
        )

    conflicts = _find_conflicts(canonical_room, b_date, start_t, end_t)
    if conflicts:
        c = conflicts[0]
        raise ValueError(
            f"{canonical_room} is busy {c['start_time']}–{c['end_time']}. "
            "Try find_available_rooms for another room."
        )

    return {
        "available": True,
        "room_name": canonical_room,
        "capacity": capacity,
        "date": b_date.isoformat(),
        "start_time": start_t.strftime("%H:%M"),
        "end_time": end_t.strftime("%H:%M"),
    }


@mcp.tool()
def find_available_rooms(
    booking_date: str,
    start_time: str,
    end_time: str,
    attendees: int,
) -> list[dict[str, Any]]:
    """
    Find all meeting rooms that are free for the requested date/time and fit the number of attendees.
    booking_date: YYYY-MM-DD, start_time/end_time: HH:MM (24h).
    """
    b_date, start_t, end_t = _parse_and_validate_slot(booking_date, start_time, end_time)

    if attendees < 1:
        raise ValueError("Attendees must be at least 1.")

    available_rooms = []
    for name, info in ROOMS.items():
        if info["capacity"] >= attendees and not _find_conflicts(name, b_date, start_t, end_t):
            available_rooms.append({"room_name": name, **info})

    if not available_rooms:
        raise ValueError(
            f"No rooms are free on {b_date.isoformat()} from {start_t.strftime('%H:%M')} to "
            f"{end_t.strftime('%H:%M')} for {attendees} attendees. Try a different time or date."
        )

    return sorted(available_rooms, key=lambda r: r["capacity"])


@mcp.tool()
def book_room(
    employee_id: str,
    room_name: str,
    booking_date: str,
    start_time: str,
    end_time: str,
    attendees: int,
    purpose: str = "Meeting",
) -> dict[str, Any]:
    """
    Book a meeting room for an employee. Enforces all scheduling, capacity, and conflict rules.
    booking_date: YYYY-MM-DD, start_time/end_time: HH:MM (24h).
    """
    emp_id = employee_id.strip()
    if not emp_id:
        raise ValueError("employee_id is required. Ask the employee for their ID.")

    canonical_room = _resolve_room_name(room_name)
    b_date, start_t, end_t = _parse_and_validate_slot(booking_date, start_time, end_time)

    if attendees < 1:
        raise ValueError("Attendees must be at least 1.")

    capacity = ROOMS[canonical_room]["capacity"]
    if attendees > capacity:
        raise ValueError(
            f"{canonical_room} holds at most {capacity} people, which is too small for {attendees} attendees. "
            "Try find_available_rooms for another room."
        )

    conflicts = _find_conflicts(canonical_room, b_date, start_t, end_t)
    if conflicts:
        c = conflicts[0]
        raise ValueError(
            f"{canonical_room} is busy {c['start_time']}–{c['end_time']}. "
            "Try find_available_rooms for another room."
        )

    booking_id = f"BK-{uuid.uuid4().hex[:6].upper()}"
    record = {
        "booking_id": booking_id,
        "employee_id": emp_id,
        "room_name": canonical_room,
        "date": b_date.isoformat(),
        "start_time": start_t.strftime("%H:%M"),
        "end_time": end_t.strftime("%H:%M"),
        "attendees": attendees,
        "purpose": purpose,
    }
    BOOKINGS[booking_id] = record
    return record


@mcp.tool()
def cancel_booking(booking_id: str, employee_id: str) -> dict[str, Any]:
    """Cancel an existing booking. Only the employee who made the booking can cancel it."""
    b_id = booking_id.strip().upper()
    emp_id = employee_id.strip()

    if not emp_id:
        raise ValueError("employee_id is required to verify ownership before cancelling.")

    booking = BOOKINGS.get(b_id)
    if not booking:
        raise ValueError(
            f"Booking '{booking_id}' was not found. Ask the employee to double-check the booking ID."
        )

    if booking["employee_id"].lower() != emp_id.lower():
        raise ValueError(
            f"Booking {b_id} belongs to another employee and cannot be cancelled by {emp_id}."
        )

    removed = BOOKINGS.pop(b_id)
    return {"cancelled": True, **removed}


if __name__ == "__main__":
    mcp.run(transport="stdio")