from datetime import datetime, timedelta
from urllib.parse import quote_plus, urlencode

from decimal import Decimal, InvalidOperation, ROUND_CEILING

from django.db import models
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.contrib import messages
from django.contrib.messages import get_messages
from django.shortcuts import redirect
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, send_mail
from django.core import signing
from django.core.signing import BadSignature, SignatureExpired
from django.template.loader import render_to_string
from django.utils import timezone

from .data import CITIES, PARKING_LOTS
from .models import (
    AdminAccount,
    AnalyticsReport,
    Notification,
    ParkingLot,
    ParkingSlot,
    Payment,
    Reservation,
    UserAccount,
)

LOT_FALLBACK_IMAGES = [
    "https://images.unsplash.com/photo-1640158616336-414ec321d49a?auto=format&fit=crop&fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
    "https://images.unsplash.com/photo-1727238451791-af16e7f7999b?auto=format&fit=crop&fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
    "https://images.unsplash.com/photo-1749871615219-9c259798699f?auto=format&fit=crop&fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
    "https://images.unsplash.com/photo-1732936769702-0dba122208f1?auto=format&fit=crop&fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
    "https://images.unsplash.com/photo-1723750433002-c20df78d3ae7?fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.0.3&q=60&w=1200",
    "https://images.unsplash.com/photo-1757793273971-dea04b4d5419?auto=format&fit=crop&fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
]

CITY_FALLBACK_IMAGES = [
    "https://images.unsplash.com/photo-1549571512-36c4755d4caa?fm=jpg&ixid=M3wxMjA3fDB8MHxwaG90by1wYWdlfHx8fGVufDB8fHx8fA%3D%3D&ixlib=rb-4.1.0&q=60&w=1200",
]

PARKING_CATALOG_LOOKUP = {lot["name"].strip().lower(): lot for lot in PARKING_LOTS}
PARKING_TYPE_LOOKUP = {name: lot.get("type", "covered") for name, lot in PARKING_CATALOG_LOOKUP.items()}
PARKING_TYPE_OPTIONS = [
    {"value": "", "label": "All Types"},
    {"value": "covered", "label": "Covered"},
    {"value": "open", "label": "Open"},
    {"value": "multi-level", "label": "Multi-Level"},
]
PARKING_TYPE_CARDS = [
    {
        "key": "open",
        "label": "Open",
        "title": "Open Air Parking",
        "description": "Quick entry-exit zone with outdoor access and faster maneuvering.",
        "helper": "Best for short stays and easy roadside movement.",
    },
    {
        "key": "covered",
        "label": "Covered",
        "title": "Covered Parking",
        "description": "Roof-protected area that keeps vehicles safer from sun, rain, and dust.",
        "helper": "Best for daily parking and weather protection.",
    },
    {
        "key": "multi-level",
        "label": "Multi-Level",
        "title": "Multi-Level Parking",
        "description": "Structured floors with better organization and guided slot selection.",
        "helper": "Best for busy malls, events, and large parking facilities.",
    },
]
MULTI_LEVEL_SECTION_LABELS = {
    "A": ("L1", "Level 1"),
    "B": ("L2", "Level 2"),
    "C": ("L3", "Level 3"),
    "L1": ("L1", "Level 1"),
    "L2": ("L2", "Level 2"),
    "L3": ("L3", "Level 3"),
}


def _parking_type_for_lot(parking):
    if parking is None:
        return "covered"

    catalog_lot = _catalog_lot_details(parking)
    if catalog_lot:
        return catalog_lot.get("type", "covered")

    hint_text = " ".join(
        [
            getattr(parking, "lot_name", "") or "",
            getattr(parking, "location", "") or "",
            getattr(parking, "operating_hours", "") or "",
        ]
    ).lower()
    if "multi" in hint_text or "level" in hint_text or "mall" in hint_text:
        return "multi-level"
    if "open" in hint_text or "lake" in hint_text or "ground" in hint_text:
        return "open"
    return "covered"


def _catalog_lot_details(parking):
    if parking is None:
        return {}

    lot_name = (getattr(parking, "lot_name", "") or "").strip().lower()
    return PARKING_CATALOG_LOOKUP.get(lot_name, {})


def _parking_type_label(type_key):
    labels = {
        "covered": "Covered",
        "open": "Open",
        "multi-level": "Multi-Level",
    }
    return labels.get(type_key, type_key.replace("-", " ").title())


def _parking_type_cards(active_type):
    cards = []
    for item in PARKING_TYPE_CARDS:
        cards.append({**item, "is_active": item["key"] == active_type})
    return cards


def _slot_section_details(parking_type, row_key):
    normalized_key = (row_key or "A").upper()
    if parking_type == "multi-level":
        if normalized_key in MULTI_LEVEL_SECTION_LABELS:
            return MULTI_LEVEL_SECTION_LABELS[normalized_key]
        if normalized_key.startswith("L") and normalized_key[1:].isdigit():
            return normalized_key, f"Level {normalized_key[1:]}"
        return normalized_key, f"Level {normalized_key}"
    if parking_type == "open":
        return normalized_key, f"Open Zone {normalized_key}"
    return normalized_key, f"Covered Zone {normalized_key}"


def _slot_location_hint(section_label, position, total, parking_type):
    if total <= 1:
        zone = "single slot section"
    elif position <= max(1, total // 3):
        zone = "near the main entry" if parking_type != "multi-level" else "near the lift and entry ramp"
    elif position >= max(2, total - (total // 3)):
        zone = "towards the rear side" if parking_type != "multi-level" else "towards the far end of this level"
    else:
        zone = "close to the center lane"
    return f"{section_label}, {zone}"

def _base_context():
    return {
        "nav_links": [
            {"label": "Home", "url": "/"},
            {"label": "Find Parking", "url": "/search/"},
            {"label": "Dashboard", "url": "/dashboard/"},
            {"label": "Admin", "url": "/admin-dashboard/"},
        ],
    }


def _current_user(request=None):
    if request is not None:
        user_id = request.session.get("user_id")
        if not user_id:
            return None
        return UserAccount.objects.filter(user_id=user_id, status="active").first()
    return UserAccount.objects.filter(role="user", status="active").order_by("user_id").first()


def _current_admin(request=None):
    admin_id = request.session.get("admin_id") if request else None
    if admin_id:
        admin = AdminAccount.objects.filter(admin_id=admin_id).first()
        if admin:
            return admin
    return None


def _safe_next_url(value: str | None, default: str) -> str:
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return default


def _city_name(location: str) -> str:
    if not location:
        return "City"
    return location.split(",")[0].strip()


def _city_image(name: str, index: int) -> str:
    return CITY_FALLBACK_IMAGES[0]


def _parse_operating_hours(hours: str):
    # Expected like "9 AM - 11 PM" or "24/7"
    if not hours or hours.strip() == "24/7":
        return 0, 24
    try:
        parts = hours.split("-")
        start_raw = parts[0].strip()
        end_raw = parts[1].strip()
        start = datetime.strptime(start_raw, "%I %p").hour
        end = datetime.strptime(end_raw, "%I %p").hour
        return start, end
    except Exception:
        return 0, 24


def _time_slots_for_lot(parking):
    start_hour, end_hour = _parse_operating_hours(parking.operating_hours)
    slots = []
    # build 30-min slots
    for hour in range(start_hour, end_hour):
        slots.append(f"{hour:02d}:00")
        slots.append(f"{hour:02d}:30")
    if end_hour == 24:
        slots.append("23:30")
    return slots


def _available_slots(parking):
    return ParkingSlot.objects.filter(parking_lot=parking, availability_status="available").count()


def _slot_order_key(slot):
    prefix, _, suffix = slot.slot_number.partition("-")
    try:
        suffix_value = int(suffix)
    except ValueError:
        suffix_value = 9999
    return prefix or "Z", suffix_value, slot.slot_number


def _coerce_schedule_date(value=None):
    if not value:
        return timezone.localdate()
    if isinstance(value, datetime):
        return value.date()
    if hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day") and not isinstance(value, str):
        return value
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError:
        return timezone.localdate()


def _requested_booking_window(date_value, time_value, duration_value):
    if not date_value or not time_value:
        return None, None
    try:
        duration = int(duration_value or 1)
    except (TypeError, ValueError):
        duration = 1
    duration = max(1, min(duration, 24))
    schedule_date = _coerce_schedule_date(date_value)
    try:
        start_dt = timezone.make_aware(datetime.fromisoformat(f"{schedule_date.isoformat()} {time_value}"))
    except ValueError:
        return None, None
    return start_dt, start_dt + timedelta(hours=duration)


def _slot_booking_snapshots(parking, schedule_date=None, requested_start=None, requested_end=None):
    target_date = _coerce_schedule_date(schedule_date or (timezone.localtime(requested_start).date() if requested_start else None))
    day_start = timezone.make_aware(datetime.fromisoformat(f"{target_date.isoformat()} 00:00"))
    day_end = day_start + timedelta(days=1)
    reservations = (
        Reservation.objects.select_related("slot")
        .filter(
            slot__parking_lot=parking,
            reservation_status="confirmed",
            start_time__lt=day_end,
            end_time__gt=day_start,
        )
        .order_by("start_time", "reservation_id")
    )

    reservation_index = {}
    for reservation in reservations:
        reservation_index.setdefault(reservation.slot_id, []).append(reservation)

    today = timezone.localdate()
    now = timezone.now()
    snapshots = {}
    for slot_id, items in reservation_index.items():
        active_reservation = None
        upcoming_reservation = None
        if target_date == today:
            active_reservation = next((item for item in items if item.start_time <= now < item.end_time), None)
            if active_reservation is None:
                upcoming_reservation = next((item for item in items if item.end_time > now), None)
        else:
            upcoming_reservation = items[0] if items else None

        primary_reservation = active_reservation or upcoming_reservation
        is_window_conflict = bool(
            requested_start
            and requested_end
            and any(item.start_time < requested_end and item.end_time > requested_start for item in items)
        )

        if active_reservation is not None:
            start_local = timezone.localtime(active_reservation.start_time)
            end_local = timezone.localtime(active_reservation.end_time)
            snapshots[slot_id] = {
                "timeline_state": "active",
                "timeline_label": "Busy now",
                "time_range_label": f"{start_local.strftime('%I:%M %p')} - {end_local.strftime('%I:%M %p')}",
                "schedule_note": f"Till {end_local.strftime('%I:%M %p')}",
                "is_window_conflict": is_window_conflict,
            }
            continue

        if primary_reservation is not None:
            start_local = timezone.localtime(primary_reservation.start_time)
            end_local = timezone.localtime(primary_reservation.end_time)
            snapshots[slot_id] = {
                "timeline_state": "upcoming",
                "timeline_label": "Booked later" if target_date == today else "Booked on day",
                "time_range_label": f"{start_local.strftime('%I:%M %p')} - {end_local.strftime('%I:%M %p')}",
                "schedule_note": f"Starts {start_local.strftime('%I:%M %p')}",
                "is_window_conflict": is_window_conflict,
            }
            continue

        snapshots[slot_id] = {
            "timeline_state": "free",
            "timeline_label": "Free now",
            "time_range_label": "No booking on this day",
            "schedule_note": "Open for booking",
            "is_window_conflict": is_window_conflict,
        }

    return target_date, snapshots


def _slot_map_rows(parking, schedule_date=None, requested_start=None, requested_end=None):
    parking_type = _parking_type_for_lot(parking)
    target_date = _coerce_schedule_date(schedule_date or (timezone.localtime(requested_start).date() if requested_start else None))
    is_future_date = target_date > timezone.localdate()
    _, booking_snapshots = _slot_booking_snapshots(parking, schedule_date, requested_start, requested_end)
    rows = {}
    slots = sorted(ParkingSlot.objects.filter(parking_lot=parking), key=_slot_order_key)
    for slot in slots:
        prefix, _, _ = slot.slot_number.partition("-")
        row_key = (prefix or "Main").upper()
        rows.setdefault(row_key, []).append(slot)

    row_data = []
    for row_key, row_slots in rows.items():
        section_key, section_label = _slot_section_details(parking_type, row_key)
        current_row = {
            "key": row_key,
            "section_key": section_key,
            "section_label": section_label,
            "label": section_label,
            "slots": [],
            "left_slots": [],
            "right_slots": [],
        }
        total = len(row_slots)
        for position, slot in enumerate(row_slots, start=1):
            location_hint = _slot_location_hint(section_label, position, total, parking_type)
            snapshot = booking_snapshots.get(slot.slot_id, {})
            is_window_conflict = snapshot.get("is_window_conflict", False)
            is_busy_now = snapshot.get("timeline_state") == "active"
            is_marked_occupied = slot.availability_status != "available"
            status_blocks_selection = is_marked_occupied and not is_future_date
            timeline_state = snapshot.get("timeline_state", "free")
            timeline_label = snapshot.get("timeline_label", "Free now")
            time_range_label = snapshot.get("time_range_label", "No booking on this day")
            schedule_note = snapshot.get("schedule_note", "Open for booking")
            is_selectable = not status_blocks_selection and not is_busy_now and not is_window_conflict
            if status_blocks_selection or is_busy_now:
                card_state = "occupied"
                availability_note = "Currently occupied"
                if timeline_state == "free":
                    timeline_state = "occupied"
                    timeline_label = "Occupied"
                    time_range_label = "Time updating"
                    schedule_note = "Please pick another slot"
            elif is_window_conflict:
                card_state = "occupied"
                availability_note = "Conflicts with selected time"
            elif snapshot.get("timeline_state") == "upcoming":
                card_state = "scheduled"
                availability_note = "Booked later on selected day"
            else:
                card_state = "available"
                availability_note = "Available for booking"
            current_row["slots"].append(
                {
                    "id": str(slot.slot_id),
                    "number": slot.slot_number,
                    "type": slot.get_slot_type_display(),
                    "short_label": f"{slot.slot_number} ({slot.get_slot_type_display()})",
                    "section_key": section_key,
                    "section_label": section_label,
                    "location_hint": location_hint,
                    "status": slot.availability_status,
                    "is_available": not status_blocks_selection,
                    "is_selectable": is_selectable,
                    "is_window_conflict": is_window_conflict,
                    "card_state": card_state,
                    "timeline_state": timeline_state,
                    "timeline_label": timeline_label,
                    "time_range_label": time_range_label,
                    "schedule_note": schedule_note,
                    "availability_note": availability_note,
                }
            )
        midpoint = (len(current_row["slots"]) + 1) // 2
        current_row["left_slots"] = current_row["slots"][:midpoint]
        current_row["right_slots"] = current_row["slots"][midpoint:]
        current_row["available_slots"] = sum(1 for slot in current_row["slots"] if slot["is_selectable"])
        current_row["total_slots"] = len(current_row["slots"])
        row_data.append(current_row)
    return row_data


def _available_slot_choices(parking, schedule_date=None, requested_start=None, requested_end=None):
    choices = []
    for row in _slot_map_rows(parking, schedule_date=schedule_date, requested_start=requested_start, requested_end=requested_end):
        for slot in row["slots"]:
            if not slot["is_selectable"]:
                continue
            choices.append(
                {
                    "id": slot["id"],
                    "number": slot["number"],
                    "type": slot["type"],
                    "short_label": slot["short_label"],
                    "section_key": slot["section_key"],
                    "section_label": slot["section_label"],
                    "location_hint": slot["location_hint"],
                    "time_range_label": slot["time_range_label"],
                    "availability_note": slot["availability_note"],
                    "label": f"{slot['short_label']} - {slot['location_hint']}",
                }
            )
    return choices


def _slot_timing_summary(slot_map_rows):
    summary = {
        "total": 0,
        "selectable": 0,
        "busy": 0,
        "scheduled": 0,
    }
    for row in slot_map_rows:
        for slot in row["slots"]:
            summary["total"] += 1
            if slot["is_selectable"]:
                summary["selectable"] += 1
            if slot["card_state"] == "occupied":
                summary["busy"] += 1
            elif slot["card_state"] == "scheduled":
                summary["scheduled"] += 1
    return summary


def _booking_time_preview(date_value, time_value, duration_value):
    schedule_date = _coerce_schedule_date(date_value)
    try:
        duration = int(duration_value or 1)
    except (TypeError, ValueError):
        duration = 1
    duration = max(1, min(duration, 24))
    start_dt, end_dt = _requested_booking_window(schedule_date, time_value, duration)

    start_label = "Select start time"
    end_label = "Select duration"
    if start_dt is not None and end_dt is not None:
        start_local = timezone.localtime(start_dt)
        end_local = timezone.localtime(end_dt)
        start_label = start_local.strftime("%I:%M %p")
        end_label = end_local.strftime("%I:%M %p")
        if end_local.date() != start_local.date():
            end_label = f"{end_label} (+1 day)"

    return {
        "date_label": schedule_date.strftime("%d %b %Y"),
        "start_label": start_label,
        "end_label": end_label,
        "duration_label": f"{duration} hour{'s' if duration != 1 else ''}",
    }


def _level_options(slot_map_rows):
    return [
        {
            "key": row["section_key"],
            "label": row["section_label"],
            "available_slots": row["available_slots"],
            "total_slots": row["total_slots"],
            "helper": f"{row['available_slots']}/{row['total_slots']} slots available",
        }
        for row in slot_map_rows
    ]


def _lot_image(parking) -> str:
    catalog_lot = _catalog_lot_details(parking)
    if catalog_lot.get("image"):
        return catalog_lot["image"]
    if getattr(parking, "image_url", ""):
        return parking.image_url
    return LOT_FALLBACK_IMAGES[(parking.parking_lot_id - 1) % len(LOT_FALLBACK_IMAGES)]


def _lot_rating(parking) -> float:
    catalog_lot = _catalog_lot_details(parking)
    return catalog_lot.get("rating", 4.5)


def _lot_features(parking):
    catalog_lot = _catalog_lot_details(parking)
    return catalog_lot.get("features", ["CCTV", "24/7 Security"])


def _parking_detail_context(parking, available_slots, occupied_slots, availability_pct, user, default_duration, time_slots, map_url, **extra):
    parking_type = _parking_type_for_lot(parking)
    booking_form = {
        "vehicle_number": "",
        "vehicle_model": "",
        "slot_id": "",
        "level": "",
        "date": "",
        "start_time": "",
        "duration": default_duration,
        "payment_method": "card",
        "payment_reference": "",
    }
    if "booking_form" in extra:
        booking_form = {**booking_form, **extra["booking_form"]}

    booking_form["payment_method"] = _normalized_payment_method(booking_form.get("payment_method"))

    selected_duration = booking_form.get("duration") or default_duration
    try:
        selected_duration = int(selected_duration)
    except (TypeError, ValueError):
        selected_duration = default_duration

    schedule_date_value = booking_form.get("date") or timezone.localdate().isoformat()
    requested_start, requested_end = _requested_booking_window(schedule_date_value, booking_form.get("start_time"), selected_duration)
    available_slot_choices = _available_slot_choices(
        parking,
        schedule_date=schedule_date_value,
        requested_start=requested_start,
        requested_end=requested_end,
    )
    slot_map_rows = _slot_map_rows(
        parking,
        schedule_date=schedule_date_value,
        requested_start=requested_start,
        requested_end=requested_end,
    )
    slot_timing_summary = _slot_timing_summary(slot_map_rows)
    slot_schedule_date = _coerce_schedule_date(schedule_date_value)
    booking_time_preview = _booking_time_preview(schedule_date_value, booking_form.get("start_time"), selected_duration)
    level_options = _level_options(slot_map_rows) if parking_type == "multi-level" else []
    selected_slot_id = str(booking_form.get("slot_id") or "")
    all_slots = [slot for row in slot_map_rows for slot in row["slots"]]
    selected_slot = next((slot for slot in all_slots if slot["id"] == selected_slot_id), None)
    selected_level_key = str(booking_form.get("level") or "")
    if selected_slot and not selected_level_key:
        selected_level_key = selected_slot["section_key"]
    if parking_type == "multi-level" and not selected_level_key and level_options:
        selected_level_key = level_options[0]["key"]
    selected_level = next((level for level in level_options if level["key"] == selected_level_key), None)
    selected_slot_label = selected_slot["short_label"] if selected_slot else "Choose a slot"
    selected_slot_hint = selected_slot["location_hint"] if selected_slot else "Use Check Layout to see where each slot is located."
    selected_slot_note = selected_slot["availability_note"] if selected_slot else "Select date and start time to compare slot windows."
    selected_slot_time_label = selected_slot["time_range_label"] if selected_slot else "No slot timing selected yet."
    selected_level_label = selected_level["label"] if selected_level else "Choose a level"
    booking_form["level"] = selected_level_key

    context = {
        **_base_context(),
        "parking": {
            "id": parking.parking_lot_id,
            "name": parking.lot_name,
            "location": parking.location,
            "price_per_hour": parking.price_per_hour,
            "total_slots": parking.total_slots,
            "available_slots": available_slots,
            "features": _lot_features(parking),
            "image": _lot_image(parking),
            "type": parking_type,
            "type_label": _parking_type_label(parking_type),
            "operating_hours": parking.operating_hours,
        },
        "availability_pct": availability_pct,
        "occupied_slots": occupied_slots,
        "user": user,
        "default_duration": default_duration,
        "selected_duration": selected_duration,
        "total_price": parking.price_per_hour * selected_duration,
        "time_slots": time_slots,
        "map_url": map_url,
        "min_booking_date": timezone.localdate().isoformat(),
        "available_slot_choices": available_slot_choices,
        "slot_map_rows": slot_map_rows,
        "parking_type_cards": _parking_type_cards(parking_type),
        "show_level_selector": parking_type == "multi-level",
        "level_options": level_options,
        "selected_level_key": selected_level_key,
        "selected_level_label": selected_level_label,
        "selected_slot_label": selected_slot_label,
        "selected_slot_hint": selected_slot_hint,
        "selected_slot_note": selected_slot_note,
        "selected_slot_time_label": selected_slot_time_label,
        "slot_schedule_date_label": slot_schedule_date.strftime("%d %b %Y"),
        "slot_timing_summary": slot_timing_summary,
        "booking_time_preview": booking_time_preview,
        "booking_form": booking_form,
        "payment_method_label": _payment_method_label(booking_form.get("payment_method")),
        "show_verification_notice": False,
    }
    context.update(extra)
    return context


def _normalized_payment_method(value):
    normalized = (value or "").strip().lower()
    available_methods = {choice[0] for choice in Payment.METHOD_CHOICES}
    return normalized if normalized in available_methods else "card"


def _payment_method_label(value):
    return dict(Payment.METHOD_CHOICES).get(value, (value or "Payment").replace("_", " ").title())


def _payment_status_label(value):
    return dict(Payment.STATUS_CHOICES).get(value, (value or "Pending").replace("_", " ").title())


def _payment_reference_value(payment_method, booking_id, provided_reference=""):
    reference = (provided_reference or "").strip()
    if reference:
        return reference
    prefix = "COD" if payment_method == "cod" else "PAY"
    return f"{prefix}-{booking_id:05d}"


def _booking_receipt_context(user, reservation, payment):
    lot = reservation.slot.parking_lot
    start_local = timezone.localtime(reservation.start_time)
    end_local = timezone.localtime(reservation.end_time)
    paid_local = timezone.localtime(payment.payment_date)
    duration_hours = max(1, int((reservation.end_time - reservation.start_time).total_seconds() // 3600))
    base_url = getattr(settings, "APP_BASE_URL", "").rstrip("/")
    is_payment_pending = payment.payment_status == "pending"

    return {
        "brand_name": "ParkEase",
        "customer_name": user.name,
        "customer_email": user.email,
        "customer_mobile": user.mobile_no or "-",
        "lot_name": lot.lot_name,
        "lot_location": lot.location,
        "slot_number": reservation.slot.slot_number,
        "booking_id": f"BK-{reservation.reservation_id:05d}",
        "payment_reference": payment.transaction_reference or _payment_reference_value(payment.payment_method, reservation.reservation_id),
        "payment_method": _payment_method_label(payment.payment_method),
        "payment_status": _payment_status_label(payment.payment_status),
        "amount_paid": f"{payment.amount:.2f}",
        "price_per_hour": f"{lot.price_per_hour:.2f}",
        "duration_hours": duration_hours,
        "vehicle_number": reservation.vehicle_number or "-",
        "vehicle_model": reservation.vehicle_model or "-",
        "start_on": start_local.strftime("%d %b %Y, %I:%M %p"),
        "end_on": end_local.strftime("%d %b %Y, %I:%M %p"),
        "paid_on": paid_local.strftime("%d %b %Y, %I:%M %p"),
        "payment_headline": "Parking booking confirmed and payment pending"
        if is_payment_pending
        else "Parking booking confirmed and payment received",
        "amount_label": "Amount Due" if is_payment_pending else "Amount Paid",
        "payment_date_label": "Cash Payment" if is_payment_pending else "Paid On",
        "payment_date_value": "Cash booking selected. Please pay at the parking location when you arrive."
        if is_payment_pending
        else paid_local.strftime("%d %b %Y, %I:%M %p"),
        "total_label": "Total Due" if is_payment_pending else "Total Paid",
        "status_icon": "!" if is_payment_pending else "&#10003;",
        "status_icon_background": "#f59e0b" if is_payment_pending else "#22c55e",
        "status_badge_background": "#fef3c7" if is_payment_pending else "#dcfce7",
        "status_badge_color": "#92400e" if is_payment_pending else "#166534",
        "dashboard_url": f"{base_url}/dashboard/",
        "support_email": settings.DEFAULT_FROM_EMAIL,
    }


def _send_booking_receipt_email(user, reservation, payment):
    if not getattr(user, "email", ""):
        return

    context = _booking_receipt_context(user, reservation, payment)
    is_payment_pending = payment.payment_status == "pending"
    subject = (
        f"Parking Booking Confirmed - Payment Pending - {context['lot_name']}"
        if is_payment_pending
        else f"Parking Booking Receipt - {context['lot_name']}"
    )
    payment_summary_line = (
        "Your parking booking has been confirmed. Cash booking is selected, so payment is pending until arrival."
        if is_payment_pending
        else "Your parking booking has been confirmed and payment was received successfully."
    )
    text_body = (
        f"Hello {context['customer_name']},\n\n"
        f"{payment_summary_line}\n\n"
        f"Booking ID: {context['booking_id']}\n"
        f"Parking Lot: {context['lot_name']}\n"
        f"Location: {context['lot_location']}\n"
        f"Slot: {context['slot_number']}\n"
        f"Vehicle Number: {context['vehicle_number']}\n"
        f"Vehicle Model: {context['vehicle_model']}\n"
        f"Start: {context['start_on']}\n"
        f"End: {context['end_on']}\n"
        f"Duration: {context['duration_hours']} hour(s)\n"
        f"{context['amount_label']}: Rs {context['amount_paid']}\n"
        f"Payment Method: {context['payment_method']}\n"
        f"Payment Reference: {context['payment_reference']}\n"
        f"{context['payment_date_label']}: {context['payment_date_value']}\n\n"
        f"Manage your booking: {context['dashboard_url']}\n\n"
        "Thank you for choosing ParkEase."
    )
    html_body = render_to_string("parking/emails/booking_receipt.html", context)

    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    message.attach_alternative(html_body, "text/html")
    message.send(fail_silently=True)


def _send_booking_notifications(user, reservation, payment):
    lot = reservation.slot.parking_lot
    payment_status_label = _payment_status_label(payment.payment_status)
    payment_method_label = _payment_method_label(payment.payment_method)
    admin_subject = f"New Booking: {lot.lot_name}"
    admin_body = (
        "A new parking booking has been created.\n\n"
        f"User: {user.name} ({user.email})\n"
        f"Parking Lot: {lot.lot_name}\n"
        f"Slot: {reservation.slot.slot_number}\n"
        f"Start: {reservation.start_time}\n"
        f"End: {reservation.end_time}\n"
        f"Amount: {payment.amount}\n"
        f"Payment Method: {payment_method_label}\n"
        f"Payment Status: {payment_status_label}\n"
    )

    Notification.objects.create(
        user=user,
        message=(
            f"Booking confirmed for {lot.lot_name} (Slot {reservation.slot.slot_number}). "
            f"Payment is {payment_status_label.lower()} via {payment_method_label}."
        ),
        notification_type="alert",
        sent_date=timezone.now(),
    )

    admin_qs = AdminAccount.objects.all()
    admin_emails = [email for email in admin_qs.values_list("email", flat=True) if email]
    for admin in admin_qs:
        Notification.objects.create(
            admin=admin,
            message=f"New booking by {user.name} at {lot.lot_name} (Slot {reservation.slot.slot_number}).",
            notification_type="alert",
            sent_date=timezone.now(),
        )

    _send_booking_receipt_email(user, reservation, payment)

    if admin_emails:
        send_mail(
            subject=admin_subject,
            message=admin_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=admin_emails,
            fail_silently=True,
        )


def _send_registration_success_email(user):
    if not getattr(user, "email", ""):
        return

    send_mail(
        subject="Registration Successful - ParkEase",
        message=(
            f"Hello {user.name},\n\n"
            "Your ParkEase account has been created successfully.\n"
            "You can now login, explore parking spaces, and make bookings.\n\n"
            "Thank you for joining ParkEase."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )


def _send_login_notification(user):
    if not getattr(user, "email", ""):
        return

    login_time = timezone.localtime(timezone.now()).strftime("%d %b %Y, %I:%M %p")
    Notification.objects.create(
        user=user,
        message=f"Login detected for your account on {login_time}.",
        notification_type="alert",
        sent_date=timezone.now(),
    )

    send_mail(
        subject="Login Alert - ParkEase",
        message=(
            f"Hello {user.name},\n\n"
            "Your ParkEase account was logged in successfully.\n"
            f"Login time: {login_time}\n\n"
            "If this was not you, please change your password immediately."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )


def _build_absolute_url(path, request=None):
    if request is not None:
        return request.build_absolute_uri(path)
    base_url = getattr(settings, "APP_BASE_URL", "").rstrip("/")
    return f"{base_url}{path}" if base_url else path


def _email_verification_token(user):
    return signing.dumps({"user_id": user.user_id, "email": user.email}, salt="parking-email-verify")


def _send_verification_email(user, request=None):
    if not getattr(user, "email", ""):
        return

    token = _email_verification_token(user)
    verify_url = _build_absolute_url(f"/verify-email/{token}/", request)
    send_mail(
        subject="Verify Your Email - ParkEase",
        message=(
            f"Hello {user.name},\n\n"
            "Please verify your email address for your ParkEase account.\n"
            f"Verification link: {verify_url}\n\n"
            "This link will help us send your booking confirmation and alert emails correctly."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )


def _password_reset_token(user):
    return signing.dumps({"user_id": user.user_id, "email": user.email}, salt="parking-password-reset")


def _send_password_reset_email(user, request=None):
    if not getattr(user, "email", ""):
        return

    token = _password_reset_token(user)
    reset_url = _build_absolute_url(f"/reset-password/{token}/", request)
    send_mail(
        subject="Reset Your Password - ParkEase",
        message=(
            f"Hello {user.name},\n\n"
            "We received a request to reset your ParkEase password.\n"
            f"Reset link: {reset_url}\n\n"
            "If you did not request this, you can safely ignore this email."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )


def _create_expiry_alerts_for_user(user):
    if user is None:
        return 0

    now = timezone.now()
    expired_reservations = list(
        Reservation.objects.select_related("slot", "slot__parking_lot")
        .filter(
            user=user,
            reservation_status="confirmed",
            end_time__lte=now,
            expiry_alert_sent=False,
        )
        .order_by("end_time")
    )

    for reservation in expired_reservations:
        lot = reservation.slot.parking_lot
        end_time = timezone.localtime(reservation.end_time).strftime("%d %b %Y, %I:%M %p")
        Notification.objects.create(
            user=user,
            message=f"Your slot {reservation.slot.slot_number} at {lot.lot_name} ended at {end_time}.",
            notification_type="alert",
            sent_date=now,
        )
        if user.email:
            send_mail(
                subject="Parking Slot Time Completed - ParkEase",
                message=(
                    f"Hello {user.name},\n\n"
                    "Your parking slot timing has completed.\n"
                    f"Parking Lot: {lot.lot_name}\n"
                    f"Slot: {reservation.slot.slot_number}\n"
                    f"End time: {end_time}\n\n"
                    "Please extend your booking or vacate the slot if needed."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=True,
            )
        reservation.expiry_alert_sent = True

    if expired_reservations:
        Reservation.objects.bulk_update(expired_reservations, ["expiry_alert_sent"])

    return len(expired_reservations)


def _booking_error_response(
    request,
    parking,
    available_slots,
    occupied_slots,
    availability_pct,
    user,
    duration,
    time_slots,
    map_url,
    booking_form,
    error_message,
    show_verification_notice=False,
):
    if user is not None:
        Notification.objects.create(
            user=user,
            message=error_message,
            notification_type="alert",
            sent_date=timezone.now(),
        )
    messages.error(request, error_message)
    return render(
        request,
        "parking/parking_detail.html",
        _parking_detail_context(
            parking,
            available_slots,
            occupied_slots,
            availability_pct,
            user,
            duration,
            time_slots,
            map_url,
            error=error_message,
            booking_form=booking_form,
            show_verification_notice=show_verification_notice,
        ),
    )


def landing(request):
    lots = list(ParkingLot.objects.all())
    city_map = {}
    for lot in lots:
        city = _city_name(lot.location)
        city_map.setdefault(city, 0)
        city_map[city] += 1
    city_items = list(city_map.items())
    cities = [
        {
            "name": city,
            "state": "",
            "parking_count": count,
            "image": _city_image(city, index),
        }
        for index, (city, count) in enumerate(city_items, start=1)
    ]
    if not cities:
        cities = CITIES[:4]
    lot_id_by_name = {lot.lot_name: lot.parking_lot_id for lot in lots}
    def _landing_lot_payload(item):
        linked_id = lot_id_by_name.get(item["name"])
        availability_pct = 0 if not item["total_slots"] else int((item["available_slots"] / item["total_slots"]) * 100)
        return {
            "name": item["name"],
            "location": f'{item["city"]}, {item["address"]}',
            "image": item["image"],
            "price_per_hour": item["price_per_hour"],
            "available_slots": item["available_slots"],
            "total_slots": item["total_slots"],
            "availability_pct": availability_pct,
            "rating": item.get("rating", 4.5),
            "type": item.get("type", "covered"),
            "type_label": _parking_type_label(item.get("type", "covered")),
            "features": item.get("features", [])[:3],
            "details_url": f"/parking/{linked_id}/" if linked_id else f'/search/?q={quote_plus(item["name"])}',
        }

    featured_lots = [
        _landing_lot_payload(item)
        for item in sorted(PARKING_LOTS, key=lambda lot: (lot.get("rating", 0), lot.get("reviews", 0)), reverse=True)[:3]
    ]

    type_priority = {"multi-level": 3, "covered": 2, "open": 1}
    preferred_hero_lots = [item for item in PARKING_LOTS if item.get("type") != "open"]
    fallback_hero_lots = [item for item in PARKING_LOTS if item.get("type") == "open"]
    hero_gallery = []
    seen_hero_images = set()
    hero_sources = [preferred_hero_lots] if preferred_hero_lots else [fallback_hero_lots]
    for source in hero_sources:
        for item in sorted(
            source,
            key=lambda lot: (
                type_priority.get(lot.get("type", "covered"), 0),
                lot.get("rating", 0),
                lot.get("reviews", 0),
            ),
            reverse=True,
        ):
            image = item.get("image")
            if not image or image in seen_hero_images:
                continue
            seen_hero_images.add(image)
            hero_gallery.append(_landing_lot_payload(item))
            if len(hero_gallery) == 5:
                break
        if len(hero_gallery) == 5:
            break
    hero_lot = hero_gallery[0] if hero_gallery else None

    parking_collections = [
        {
            "key": "covered",
            "label": "Covered Parking",
            "count": sum(1 for item in PARKING_LOTS if item.get("type") == "covered"),
            "description": "Climate-safe bays with smoother entry, stronger security, and premium access around busy business zones.",
        },
        {
            "key": "open",
            "label": "Open Parking",
            "count": sum(1 for item in PARKING_LOTS if item.get("type") == "open"),
            "description": "Quick in-and-out parking ideal for errands, station visits, riverside stops, and shorter city stays.",
        },
        {
            "key": "multi-level",
            "label": "Multi-Level Parking",
            "count": sum(1 for item in PARKING_LOTS if item.get("type") == "multi-level"),
            "description": "Structured parking designed for malls, stadiums, and high-footfall areas where scale matters most.",
        },
    ]
    total_slots = sum(lot.total_slots for lot in lots) or sum(item["total_slots"] for item in PARKING_LOTS[:8])
    total_lots = len(lots) or len(PARKING_LOTS)
    total_cities = len(cities)
    total_users = max(570000, total_lots * 23000)
    home_metrics = [
        {
            "value": "99%",
            "label": "Accurate live slot data based on lot sync and booking history.",
        },
        {
            "value": f"{total_users // 1000}K+",
            "label": "User activity tracked across business hubs, malls, and city zones.",
        },
        {
            "value": f"{total_slots}+",
            "label": "Parking slots searchable from one clean booking experience.",
        },
    ]
    feature_sections = [
        {
            "eyebrow": "Smart discovery",
            "title": "The solution to your parking problems",
            "description": "We designed the landing experience to make nearby parking feel clear, organized, and fast for daily users.",
            "bullets": [
                "Well-organized parking information",
                "Google Maps style location guidance",
                "Integration-friendly booking flow",
            ],
            "cta_label": "Learn more",
            "cta_url": "/search/",
            "mockup_style": "wallet",
            "panel_title": "Today overview",
            "panel_lines": ["Balance ready", "2 active bookings", "Live lot status"],
        },
        {
            "eyebrow": "Guided booking",
            "title": "The solution to your parking challenges",
            "description": "The second section mirrors the alternating screenshot layout and explains the app as a smoother way to compare, choose, and reserve.",
            "bullets": [
                "Structured and clear information",
                "Google Maps integration",
                "Automotive sensor ready experience",
            ],
            "cta_label": "Explore lots",
            "cta_url": "/search/",
            "mockup_style": "listing",
            "panel_title": "My bookings",
            "panel_lines": ["Quick reserve", "Live pricing", "Fast entry access"],
        },
    ]
    testimonial_cards = [
        {
            "quote": "Parking dhoondhne mein jo time waste hota tha, woh almost khatam ho gaya. Search aur booking dono kaafi smooth lage.",
            "name": "Mihir Joshi",
            "role": "Daily commuter",
            "rating": 5,
        },
        {
            "quote": "Mall aur office dono routes ke liye useful raha. Clear pricing aur live availability sabse helpful part tha.",
            "name": "Krupa Patel",
            "role": "Weekend shopper",
            "rating": 5,
        },
        {
            "quote": "Interface simple hai aur map-style finder section se nearby parking compare karna easy ho jata hai.",
            "name": "Rahul Mehta",
            "role": "Business traveler",
            "rating": 4,
        },
        {
            "quote": "Ek hi jagah lot details, timing aur booking mil jaye to confidence badh jata hai. Yeh homepage waise hi feel deta hai.",
            "name": "Aarohi Shah",
            "role": "City explorer",
            "rating": 5,
        },
    ]
    time_filters = [
        {"label": "06:00 - 09:00", "value": "06:00-09:00"},
        {"label": "09:00 - 15:00", "value": "09:00-15:00"},
        {"label": "15:00 - 20:00", "value": "15:00-20:00"},
    ]
    duration_filters = [
        {"label": "30 mins - 2 hrs", "value": "short"},
        {"label": "2 hrs - 5 hrs", "value": "medium"},
        {"label": "5 hrs+", "value": "long"},
    ]
    context = _base_context()
    context.update(
        {
            "cities": cities,
            "featured_lots": featured_lots,
            "hero_lot": hero_lot,
            "hero_gallery": hero_gallery,
            "parking_collections": parking_collections,
            "home_metrics": home_metrics,
            "feature_sections": feature_sections,
            "testimonial_cards": testimonial_cards,
            "time_filters": time_filters,
            "duration_filters": duration_filters,
            "landing_total_lots": total_lots,
            "landing_total_cities": total_cities,
            "stats": [
                {"label": "Parking Spots", "value": f"{total_slots}+"},
                {"label": "Cities", "value": f"{total_cities}+"},
                {"label": "Happy Users", "value": f"{total_users // 1000}K+"},
                {"label": "Avg Rating", "value": "4.8"},
            ],
            "features": [
                {
                    "title": "Instant Booking",
                    "description": "Book parking spots in seconds with our lightning-fast platform",
                    "details": [
                        "Choose your parking lot, slot timing, and vehicle details in one smooth flow.",
                        "See the price before confirming so there are no last-minute surprises.",
                        "Get an instant booking confirmation with receipt details in your email.",
                    ],
                },
                {
                    "title": "100% Secure",
                    "description": "CCTV surveillance and 24/7 security at all parking locations",
                    "details": [
                        "Parking spaces are listed with security-first amenities such as CCTV and monitored entry.",
                        "Your booking stays linked to your account, so visit history and alerts remain traceable.",
                        "Confirmation emails and notifications help you keep a record of every reservation.",
                    ],
                },
                {
                    "title": "Real-Time Availability",
                    "description": "Live updates on available parking slots near you",
                    "details": [
                        "Available slot counts are refreshed so users can avoid already-full locations.",
                        "You can compare lots quickly before making a booking decision.",
                        "This reduces time wasted driving around and searching for open spaces.",
                    ],
                },
                {
                    "title": "Flexible Hours",
                    "description": "Hourly, daily, or monthly parking options to suit your needs",
                    "details": [
                        "Book for short visits, work hours, or longer parking needs depending on your routine.",
                        "The platform supports practical duration-based pricing for different use cases.",
                        "It is built to work for quick errands as well as regular daily parking.",
                    ],
                },
                {
                    "title": "Premium Locations",
                    "description": "Parking spots at prime locations in city centers",
                    "details": [
                        "Discover parking around busy commercial zones, shopping hubs, and central city areas.",
                        "Location-first search makes it easier to find nearby parking around your destination.",
                        "Useful for reducing walking distance and improving arrival convenience.",
                    ],
                },
                {
                    "title": "Easy Cancellation",
                    "description": "Cancel bookings hassle-free with instant refunds",
                    "details": [
                        "Simple booking management reduces friction when plans change unexpectedly.",
                        "A clearer cancellation flow helps users stay confident while booking in advance.",
                        "The experience is designed to keep changes transparent and user-friendly.",
                    ],
                },
            ],
            "steps": [
                {
                    "step": "01",
                    "title": "Search Location",
                    "description": "Enter your destination or browse nearby parking spots on the map",
                },
                {
                    "step": "02",
                    "title": "Choose & Book",
                    "description": "Select your preferred parking spot and book instantly",
                },
                {
                    "step": "03",
                    "title": "Park & Go",
                    "description": "Navigate to your spot and enjoy hassle-free parking",
                },
            ],
        }
    )
    return render(request, "parking/landing.html", context)


def search(request):
    query = (request.GET.get("city") or request.GET.get("q") or "").strip()
    landing_total_lots = ParkingLot.objects.count()
    selected_type = (request.GET.get("parking_type") or "").strip().lower()
    selected_date = (request.GET.get("date") or "").strip() or timezone.localdate().isoformat()
    selected_start_time = (request.GET.get("start_time") or "").strip()
    selected_duration_raw = (request.GET.get("duration") or "2").strip()
    try:
        selected_duration = int(selected_duration_raw)
    except (TypeError, ValueError):
        selected_duration = 2
    selected_duration = max(1, min(selected_duration, 12))
    search_time_slots = [f"{hour:02d}:{minute:02d}" for hour in range(6, 24) for minute in (0, 30)]
    search_duration_options = [1, 2, 4, 6, 8]
    search_booking_preview = _booking_time_preview(selected_date, selected_start_time, selected_duration)
    booking_query = urlencode(
        {
            "date": selected_date,
            **({"start_time": selected_start_time} if selected_start_time else {}),
            "duration": selected_duration,
        }
    )
    price_stats = ParkingLot.objects.aggregate(
        min_price=models.Min("price_per_hour"),
        max_price=models.Max("price_per_hour"),
    )
    min_price_value = price_stats.get("min_price") or Decimal("0")
    max_price_value = price_stats.get("max_price") or Decimal("200")
    slider_min_price = int(min_price_value.to_integral_value(rounding=ROUND_CEILING))
    slider_max_price = max(slider_min_price, int(max_price_value.to_integral_value(rounding=ROUND_CEILING)))

    min_price_raw = (request.GET.get("min_price") or "").strip()
    max_price_raw = (request.GET.get("max_price") or "").strip()
    selected_min_price = slider_min_price
    selected_max_price = slider_max_price

    if min_price_raw:
        try:
            selected_min_price = int(Decimal(min_price_raw))
        except (InvalidOperation, ValueError):
            selected_min_price = slider_min_price

    if max_price_raw:
        try:
            selected_max_price = int(Decimal(max_price_raw))
        except (InvalidOperation, ValueError):
            selected_max_price = slider_max_price

    selected_min_price = max(slider_min_price, min(selected_min_price, slider_max_price))
    selected_max_price = max(slider_min_price, min(selected_max_price, slider_max_price))
    if selected_min_price > selected_max_price:
        selected_min_price, selected_max_price = selected_max_price, selected_min_price

    results_qs = ParkingLot.objects.all()
    if query:
        q = query.lower()
        results_qs = results_qs.filter(Q(lot_name__icontains=q) | Q(location__icontains=q))
    results_qs = results_qs.filter(price_per_hour__gte=selected_min_price, price_per_hour__lte=selected_max_price)
    results = []
    result_type_counts = {option["value"]: 0 for option in PARKING_TYPE_OPTIONS if option["value"]}
    for lot in results_qs:
        type_key = _parking_type_for_lot(lot)
        if selected_type and type_key != selected_type:
            continue
        result_type_counts[type_key] = result_type_counts.get(type_key, 0) + 1
        results.append(
            {
                "id": lot.parking_lot_id,
                "name": lot.lot_name,
                "location": lot.location,
                "price_per_hour": lot.price_per_hour,
                "total_slots": lot.total_slots,
                "available_slots": lot.available_slots,
                "rating": _lot_rating(lot),
                "image": _lot_image(lot),
                "type": type_key,
                "type_label": _parking_type_label(type_key),
                "availability_pct": 0 if not lot.total_slots else int((lot.available_slots / lot.total_slots) * 100),
                "details_url": f"/parking/{lot.parking_lot_id}/" + (f"?{booking_query}" if booking_query else ""),
            }
        )

    result_type_summary = [
        {
            "key": option["value"],
            "label": option["label"],
            "count": result_type_counts.get(option["value"], 0),
            "is_active": selected_type == option["value"],
        }
        for option in PARKING_TYPE_OPTIONS
        if option["value"]
    ]
    search_suggestions = []
    seen_suggestions = set()
    for location, lot_name in ParkingLot.objects.values_list("location", "lot_name"):
        for suggestion in (location, lot_name):
            suggestion = (suggestion or "").strip()
            suggestion_key = suggestion.lower()
            if not suggestion or suggestion_key in seen_suggestions:
                continue
            seen_suggestions.add(suggestion_key)
            search_suggestions.append(suggestion)
            if len(search_suggestions) >= 6:
                break
        if len(search_suggestions) >= 6:
            break
    search_featured_lot = results[0] if results else None
    search_map_pins = results[:3]
    map_query_source = query or (search_featured_lot["location"] if search_featured_lot else "")
    search_map_url = ""
    if map_query_source:
        search_map_url = f"https://www.openstreetmap.org/export/embed.html?bbox=&marker=&q={quote_plus(map_query_source)}"
    context = _base_context()
    context.update(
        {
            "query": query,
            "selected_min_price": selected_min_price,
            "selected_max_price": selected_max_price,
            "selected_date": selected_date,
            "selected_start_time": selected_start_time,
            "selected_duration": selected_duration,
            "slider_min_price": slider_min_price,
            "slider_max_price": slider_max_price,
            "min_search_date": timezone.localdate().isoformat(),
            "selected_type": selected_type,
            "search_time_slots": search_time_slots,
            "search_duration_options": search_duration_options,
            "search_booking_preview": search_booking_preview,
            "search_featured_lot": search_featured_lot,
            "search_map_url": search_map_url,
            "search_map_pins": search_map_pins,
            "parking_type_options": PARKING_TYPE_OPTIONS,
            "results": results,
            "result_count": len(results),
            "landing_total_lots": landing_total_lots,
            "result_type_summary": result_type_summary,
            "search_suggestions": search_suggestions,
        }
    )
    return render(request, "parking/search.html", context)


def parking_detail(request, parking_id: str):
    parking = ParkingLot.objects.filter(parking_lot_id=parking_id).first()
    if parking is None:
        raise Http404("Parking not found")
    time_slots = _time_slots_for_lot(parking)
    map_query = quote_plus(parking.location or parking.lot_name)
    map_url = f"https://www.openstreetmap.org/export/embed.html?bbox=&marker=&q={map_query}"
    available_slots = _available_slots(parking)
    occupied_slots = parking.total_slots - available_slots
    availability_pct = 0 if not parking.total_slots else (available_slots / parking.total_slots) * 100
    if request.method == "POST":
        user = _current_user(request)
        parking_type = _parking_type_for_lot(parking)
        if user is None:
            messages.error(request, "Please login before booking a parking slot.")
            return redirect(f"/login/?next={quote_plus(request.get_full_path())}")

        try:
            duration = int(request.POST.get("duration", "1"))
        except ValueError:
            duration = 1
        duration = max(1, min(duration, 24))

        vehicle_number = (request.POST.get("vehicle_number") or "").strip()
        vehicle_model = (request.POST.get("vehicle_model") or "").strip()
        slot_id = (request.POST.get("slot_id") or "").strip()
        selected_level = (request.POST.get("level") or "").strip().upper()
        date_str = (request.POST.get("date") or "").strip()
        time_str = (request.POST.get("start_time") or "").strip()
        booking_form = {
            "vehicle_number": vehicle_number,
            "vehicle_model": vehicle_model,
            "slot_id": slot_id,
            "level": selected_level,
            "date": date_str,
            "start_time": time_str,
            "duration": duration,
            "payment_method": _normalized_payment_method(request.POST.get("payment_method")),
            "payment_reference": (request.POST.get("payment_reference") or "").strip(),
        }

        if not vehicle_number or not vehicle_model:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please enter vehicle number and vehicle model to continue.",
            )

        if not slot_id:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please select the parking slot you want to book.",
            )

        slot = ParkingSlot.objects.filter(parking_lot=parking, slot_id=slot_id).first()
        if slot is None:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please select a valid slot from this parking lot.",
            )

        if parking_type == "multi-level":
            slot_prefix, _, _ = slot.slot_number.partition("-")
            slot_level_key, slot_level_label = _slot_section_details(parking_type, slot_prefix)
            if not selected_level:
                return _booking_error_response(
                    request,
                    parking,
                    available_slots,
                    occupied_slots,
                    availability_pct,
                    user,
                    duration,
                    time_slots,
                    map_url,
                    booking_form,
                    "Please choose which level you want to book in the multi-level parking area.",
                )
            if selected_level != slot_level_key:
                return _booking_error_response(
                    request,
                    parking,
                    available_slots,
                    occupied_slots,
                    availability_pct,
                    user,
                    duration,
                    time_slots,
                    map_url,
                    booking_form,
                    f"Selected slot {slot.slot_number} belongs to {slot_level_label}. Please choose a slot from your selected level.",
                )

        if not date_str or not time_str:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please select both date and start time to book.",
            )
        if time_str not in time_slots:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please select a valid slot time.",
            )
        try:
            start_dt = timezone.make_aware(datetime.fromisoformat(f"{date_str} {time_str}"))
        except ValueError:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please select a valid booking date and start time.",
            )

        if start_dt <= timezone.now():
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                "Please choose a future date and time for booking.",
            )

        end_dt = start_dt + timedelta(hours=duration)

        overlapping_reservation = (
            Reservation.objects.filter(
                slot=slot,
                reservation_status="confirmed",
                start_time__lt=end_dt,
                end_time__gt=start_dt,
            )
            .order_by("start_time")
            .first()
        )
        if overlapping_reservation is not None:
            overlap_start = timezone.localtime(overlapping_reservation.start_time).strftime("%d %b %Y, %I:%M %p")
            overlap_end = timezone.localtime(overlapping_reservation.end_time).strftime("%I:%M %p")
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                f"Slot {slot.slot_number} is already booked from {overlap_start} to {overlap_end}. Please choose another time or slot.",
            )

        selectable_slot_ids = {
            choice["id"]
            for choice in _available_slot_choices(
                parking,
                schedule_date=date_str,
                requested_start=start_dt,
                requested_end=end_dt,
            )
        }
        if slot_id not in selectable_slot_ids:
            return _booking_error_response(
                request,
                parking,
                available_slots,
                occupied_slots,
                availability_pct,
                user,
                duration,
                time_slots,
                map_url,
                booking_form,
                f"Slot {slot.slot_number} is not available for the selected booking window. Please choose another slot.",
            )

        reservation = Reservation.objects.create(
            user=user,
            slot=slot,
            reservation_type="hourly",
            start_time=start_dt,
            end_time=end_dt,
            vehicle_number=vehicle_number,
            vehicle_model=vehicle_model,
            reservation_status="confirmed",
        )
        payment_method = booking_form["payment_method"]
        payment_status = "pending" if payment_method == "cod" else "success"
        payment = Payment.objects.create(
            reservation=reservation,
            amount=parking.price_per_hour * duration,
            payment_method=payment_method,
            transaction_reference=_payment_reference_value(
                payment_method,
                reservation.reservation_id,
                booking_form["payment_reference"],
            ),
            payment_status=payment_status,
            payment_date=timezone.now(),
        )

        _send_booking_notifications(user, reservation, payment)
        if payment_status == "pending":
            messages.success(
                request,
                f"Booking created successfully for Slot {slot.slot_number}. Cash booking is marked pending for your arrival.",
            )
        else:
            messages.success(request, f"Booking created successfully for Slot {slot.slot_number}.")

        return redirect(request.path)

    user = _current_user(request)
    default_duration = 1
    prefill_booking_form = {}
    for field in ("date", "start_time", "duration"):
        value = (request.GET.get(field) or "").strip()
        if value:
            prefill_booking_form[field] = value
    return render(
        request,
        "parking/parking_detail.html",
        _parking_detail_context(
            parking,
            available_slots,
            occupied_slots,
            availability_pct,
            user,
            default_duration,
            time_slots,
            map_url,
            **({"booking_form": prefill_booking_form} if prefill_booking_form else {}),
        ),
    )


def _user_workspace_context(user):
    reservations = (
        Reservation.objects.select_related("slot", "slot__parking_lot", "user")
        .filter(user=user)
        .order_by("-start_time")
    )
    bookings = []
    now = timezone.now()
    for reservation in reservations:
        lot = reservation.slot.parking_lot
        payment = Payment.objects.filter(reservation=reservation).first()
        lot_type_label = _parking_type_label(_parking_type_for_lot(lot))
        if reservation.reservation_status == "cancelled":
            booking_status = "cancelled"
        elif reservation.end_time <= now:
            booking_status = "completed"
        elif reservation.start_time <= now <= reservation.end_time:
            booking_status = "active"
        else:
            booking_status = "confirmed"
        bookings.append(
            {
                "status": booking_status,
                "parking_lot_name": lot.lot_name,
                "address": lot.location,
                "date": reservation.start_time.strftime("%d %b %Y"),
                "start_time": reservation.start_time.strftime("%I:%M %p"),
                "end_time": reservation.end_time.strftime("%I:%M %p"),
                "start_time_raw": reservation.start_time,
                "end_time_raw": reservation.end_time,
                "duration": max(1, int((reservation.end_time - reservation.start_time).total_seconds() // 3600)),
                "total_price": payment.amount if payment else 0,
                "slot_number": reservation.slot.slot_number,
                "parking_lot_id": lot.parking_lot_id,
                "reservation_id": reservation.reservation_id,
                "image": _lot_image(lot),
                "type_label": lot_type_label,
                "vehicle_number": reservation.vehicle_number or "-",
                "vehicle_model": reservation.vehicle_model or "-",
                "payment_method": payment.payment_method if payment else "-",
                "payment_method_label": _payment_method_label(payment.payment_method) if payment else "-",
                "payment_status": payment.payment_status if payment else "pending",
                "payment_status_label": _payment_status_label(payment.payment_status) if payment else "Pending",
                "booking_reference": payment.transaction_reference if payment and payment.transaction_reference else f"PE-{reservation.reservation_id:05d}",
            }
        )

    upcoming = [booking for booking in bookings if booking["status"] == "confirmed"]
    active = [booking for booking in bookings if booking["status"] == "active"]
    past = [booking for booking in bookings if booking["status"] in {"completed", "cancelled"}]
    featured_booking = active[0] if active else upcoming[0] if upcoming else bookings[0] if bookings else None
    vehicle_count = len({booking["vehicle_number"] for booking in bookings if booking["vehicle_number"] != "-"})

    recent_vehicles = []
    seen_vehicle_numbers = set()
    for booking in bookings:
        vehicle_number = booking["vehicle_number"]
        if vehicle_number == "-" or vehicle_number in seen_vehicle_numbers:
            continue
        seen_vehicle_numbers.add(vehicle_number)
        recent_vehicles.append({"number": vehicle_number, "model": booking["vehicle_model"]})

    notifications = list(Notification.objects.filter(user=user).order_by("-sent_date")[:5])
    member_since = timezone.localtime(user.created_at)
    member_days = max(1, (timezone.localdate() - member_since.date()).days)
    booking_spend_total = sum((booking["total_price"] or 0) for booking in bookings if booking["payment_status"] == "success")
    booking_total = len(bookings)
    total_hours = sum((booking["duration"] or 0) for booking in bookings)
    profile_completion = round(
        (
            sum(
                [
                    1 if (user.name or "").strip() else 0,
                    1 if (user.email or "").strip() else 0,
                    1 if (user.mobile_no or "").strip() else 0,
                    1 if vehicle_count else 0,
                ]
            )
            / 4
        )
        * 100
    )
    usage_score = min(98, 38 + booking_total * 6 + vehicle_count * 5 + min(member_days // 15, 18))
    booking_status_counts = {
        "active": len(active),
        "confirmed": len(upcoming),
        "completed": sum(1 for booking in bookings if booking["status"] == "completed"),
        "cancelled": sum(1 for booking in bookings if booking["status"] == "cancelled"),
    }
    booking_mix_total = max(1, sum(booking_status_counts.values()))
    booking_mix = [
        {
            "label": "Live now",
            "value": booking_status_counts["active"],
            "percent": round((booking_status_counts["active"] / booking_mix_total) * 100),
            "tone": "is-emerald",
        },
        {
            "label": "Scheduled",
            "value": booking_status_counts["confirmed"],
            "percent": round((booking_status_counts["confirmed"] / booking_mix_total) * 100),
            "tone": "is-cobalt",
        },
        {
            "label": "Completed",
            "value": booking_status_counts["completed"],
            "percent": round((booking_status_counts["completed"] / booking_mix_total) * 100),
            "tone": "is-amber",
        },
        {
            "label": "Cancelled",
            "value": booking_status_counts["cancelled"],
            "percent": round((booking_status_counts["cancelled"] / booking_mix_total) * 100),
            "tone": "is-rose",
        },
    ]

    return {
        "user": user,
        "vehicle_count": vehicle_count,
        "bookings": bookings,
        "upcoming": upcoming,
        "active": active,
        "past": past,
        "recent_vehicles": recent_vehicles,
        "notifications": notifications,
        "featured_booking": featured_booking,
        "member_since": member_since,
        "member_days": member_days,
        "booking_spend_total": booking_spend_total,
        "booking_total": booking_total,
        "total_hours": total_hours,
        "profile_completion": profile_completion,
        "usage_score": usage_score,
        "booking_mix": booking_mix,
    }


def _profile_form_data(user, source=None):
    source = source or {}
    return {
        "name": (source.get("name") if "name" in source else user.name) or "",
        "email": (source.get("email") if "email" in source else user.email) or "",
        "mobile_no": (source.get("mobile_no") if "mobile_no" in source else user.mobile_no) or "",
    }


def dashboard(request):
    user = _current_user(request)
    if request.session.get("user_id") is None or user is None:
        messages.error(request, "Please login to view your dashboard.")
        return redirect("/login/")

    created_alerts = _create_expiry_alerts_for_user(user)
    if created_alerts:
        messages.warning(request, f"{created_alerts} alert notification sent for completed slot timing.")

    context = _base_context()
    context.update(_user_workspace_context(user))
    context["dashboard_messages"] = list(get_messages(request))
    return render(request, "parking/dashboard_workspace.html", context)


def my_bookings(request):
    user = _current_user(request)
    if request.session.get("user_id") is None or user is None:
        messages.error(request, "Please login to view your bookings.")
        return redirect(f"/login/?next={quote_plus('/my-bookings/')}")

    context = _base_context()
    workspace = _user_workspace_context(user)
    context.update(workspace)
    context["booking_sections"] = [
        {
            "id": "active-bookings",
            "eyebrow": "Live now",
            "title": "Active parking sessions",
            "description": "Trips currently in progress, with direct links back to the parking lot and slot details.",
            "bookings": workspace["active"],
            "empty_message": "No live parking session right now. Your next booking will appear here as soon as it starts.",
        },
        {
            "id": "upcoming-bookings",
            "eyebrow": "Scheduled next",
            "title": "Upcoming reservations",
            "description": "Everything already booked for your next arrival window.",
            "bookings": workspace["upcoming"],
            "empty_message": "No upcoming reservation yet. Browse parking lots to schedule your next stop.",
        },
        {
            "id": "booking-history",
            "eyebrow": "History",
            "title": "Past parking history",
            "description": "Completed and cancelled visits kept in one place for quick reference.",
            "bookings": workspace["past"],
            "empty_message": "Your completed and cancelled bookings will be listed here once you start parking with ParkEase.",
        },
    ]
    context["bookings_page_highlights"] = [
        {
            "label": "Total bookings",
            "value": workspace["booking_total"],
            "helper": "Saved reservations",
        },
        {
            "label": "Live now",
            "value": len(workspace["active"]),
            "helper": "Currently running",
        },
        {
            "label": "Total spend",
            "value": f"Rs {workspace['booking_spend_total']:.0f}",
            "helper": "Across all payments",
        },
        {
            "label": "Vehicles",
            "value": workspace["vehicle_count"],
            "helper": "Recently used",
        },
    ]
    return render(request, "parking/my_bookings.html", context)


def admin_dashboard(request):
    admin_user = _current_admin(request)
    if admin_user is None:
        messages.error(request, "Please login with an admin account to access the admin dashboard.")
        return redirect("/login/")

    parking_lots = list(ParkingLot.objects.all())
    for lot in parking_lots:
        lot.display_image = _lot_image(lot)
    successful_payments = Payment.objects.filter(payment_status="success")
    total_revenue = successful_payments.aggregate(total=models.Sum("amount")).get("total") or 0
    total_bookings = Reservation.objects.count()
    total_slots = ParkingLot.objects.all().aggregate(total=models.Sum("total_slots")).get("total") or 0
    occupied_slots = (
        ParkingLot.objects.all()
        .aggregate(total=models.Sum(models.F("total_slots") - models.F("available_slots")))
        .get("total")
        or 0
    )
    occupancy_rate = round((occupied_slots / total_slots) * 100, 1) if total_slots else 0
    bookings = list(Reservation.objects.select_related("slot", "slot__parking_lot", "user").all())
    payments_by_reservation = {
        payment.reservation_id: payment
        for payment in Payment.objects.select_related("reservation").all()
    }

    for booking in bookings:
        payment = payments_by_reservation.get(booking.reservation_id)
        booking.payment_amount = payment.amount if payment and payment.payment_status == "success" else 0

    booking_status_counts = {
        "confirmed": sum(1 for booking in bookings if booking.reservation_status == "confirmed"),
        "cancelled": sum(1 for booking in bookings if booking.reservation_status == "cancelled"),
    }
    booking_status_total = max(1, sum(booking_status_counts.values()))
    booking_status_cards = [
        {
            "label": "Confirmed",
            "value": booking_status_counts["confirmed"],
            "percent": round((booking_status_counts["confirmed"] / booking_status_total) * 100),
            "tone": "text-green-300",
            "bar_class": "from-green-500 to-emerald-400",
        },
        {
            "label": "Cancelled",
            "value": booking_status_counts["cancelled"],
            "percent": round((booking_status_counts["cancelled"] / booking_status_total) * 100),
            "tone": "text-pink-300",
            "bar_class": "from-pink-500 to-rose-400",
        },
    ]

    lot_analytics = []
    for lot in parking_lots:
        lot_bookings = [booking for booking in bookings if booking.slot.parking_lot_id == lot.parking_lot_id]
        lot_revenue = sum(
            (
                payments_by_reservation.get(booking.reservation_id).amount
                if payments_by_reservation.get(booking.reservation_id)
                and payments_by_reservation.get(booking.reservation_id).payment_status == "success"
                else 0
            )
            for booking in lot_bookings
        )
        lot_occupied = max(0, lot.total_slots - lot.available_slots)
        lot_occupancy = round((lot_occupied / lot.total_slots) * 100, 1) if lot.total_slots else 0
        lot_analytics.append(
            {
                "id": lot.parking_lot_id,
                "name": lot.lot_name,
                "bookings": len(lot_bookings),
                "revenue": lot_revenue,
                "occupancy": lot_occupancy,
                "available_slots": lot.available_slots,
                "occupied_slots": lot_occupied,
            }
        )

    max_lot_revenue = max([item["revenue"] for item in lot_analytics], default=0) or 1
    max_lot_bookings = max([item["bookings"] for item in lot_analytics], default=0) or 1
    for item in lot_analytics:
        item["revenue_percent"] = round((item["revenue"] / max_lot_revenue) * 100) if max_lot_revenue else 0
        item["bookings_percent"] = round((item["bookings"] / max_lot_bookings) * 100) if max_lot_bookings else 0
        lot_ref = next((lot for lot in parking_lots if lot.parking_lot_id == item["id"]), None)
        item["image"] = lot_ref.display_image if lot_ref else ""
        item["location"] = lot_ref.location if lot_ref else ""
        total_slots_for_lot = getattr(lot_ref, "total_slots", 0) if lot_ref else 0
        available_slots_for_lot = getattr(lot_ref, "available_slots", 0) if lot_ref else 0
        item["availability_percent"] = round((available_slots_for_lot / total_slots_for_lot) * 100) if total_slots_for_lot else 0
        item["health_label"] = "High demand" if item["occupancy"] >= 80 else "Steady demand" if item["occupancy"] >= 50 else "Open capacity"
        item["health_tone"] = "is-rose" if item["occupancy"] >= 80 else "is-cobalt" if item["occupancy"] >= 50 else "is-emerald"

    top_revenue_lots = sorted(lot_analytics, key=lambda item: item["revenue"], reverse=True)[:4]
    top_booking_lots = sorted(lot_analytics, key=lambda item: item["bookings"], reverse=True)[:4]
    recent_bookings = bookings[:6]
    available_slots = max(0, total_slots - occupied_slots)
    open_capacity_rate = round((available_slots / total_slots) * 100, 1) if total_slots else 0
    avg_revenue_per_booking = round((total_revenue / total_bookings), 2) if total_bookings else 0
    avg_bookings_per_lot = round((total_bookings / len(parking_lots)), 1) if parking_lots else 0
    active_lot_count = sum(1 for lot in parking_lots if lot.status == "active")
    admin_highlights = [
        {
            "label": "Avg revenue / booking",
            "value": avg_revenue_per_booking,
            "display": f"Rs {avg_revenue_per_booking:,.2f}",
            "helper": "ticket yield",
        },
        {
            "label": "Bookings / lot",
            "value": avg_bookings_per_lot,
            "display": f"{avg_bookings_per_lot:.1f}",
            "helper": "portfolio spread",
        },
        {
            "label": "Open capacity",
            "value": open_capacity_rate,
            "display": f"{open_capacity_rate:.1f}%",
            "helper": "slots ready",
        },
        {
            "label": "Active locations",
            "value": active_lot_count,
            "display": str(active_lot_count),
            "helper": "currently enabled",
        },
    ]

    context = _base_context()
    context.update(
        {
            "admin_user": admin_user,
            "parking_lots": parking_lots,
            "bookings": bookings,
            "total_revenue": total_revenue,
            "total_bookings": total_bookings,
            "total_slots": total_slots,
            "occupied_slots": occupied_slots,
            "occupancy_rate": occupancy_rate,
            "booking_status_cards": booking_status_cards,
            "top_revenue_lots": top_revenue_lots,
            "top_booking_lots": top_booking_lots,
            "recent_bookings": recent_bookings,
            "available_slots": available_slots,
            "open_capacity_rate": open_capacity_rate,
            "avg_revenue_per_booking": avg_revenue_per_booking,
            "avg_bookings_per_lot": avg_bookings_per_lot,
            "active_lot_count": active_lot_count,
            "admin_highlights": admin_highlights,
        }
    )
    context["dashboard_messages"] = list(get_messages(request))
    return render(request, "parking/admin_dashboard.html", context)


def login_view(request):
    context = _base_context()
    next_url = _safe_next_url(request.POST.get("next") or request.GET.get("next"), "/dashboard/")
    login_from_booking = next_url.startswith("/parking/")
    context.update(
        {
            "next_url": next_url,
            "login_showcase_eyebrow": "Continue booking" if login_from_booking else "Welcome back",
            "login_showcase_title": "Jump back into your booking without losing your slot."
            if login_from_booking
            else "Enter a calmer parking workspace.",
            "login_showcase_copy": "Sign in once and we will take you straight back to your selected parking page so you can finish the reservation in seconds."
            if login_from_booking
            else "Check live bookings, manage your parking plans, and pick up exactly where you left off with one clean login flow.",
            "login_chip_primary": "Return to selected parking" if login_from_booking else "Live booking history",
            "login_chip_secondary": "Secure checkout resume" if login_from_booking else "Quick dashboard access",
            "login_chip_tertiary": "Payment-ready flow" if login_from_booking else "Alerts and receipts ready",
            "login_support_label": "After login" if login_from_booking else "Why login",
            "login_support_title": "You will be sent back to your parking booking page immediately."
            if login_from_booking
            else "Bookings, vehicles, alerts, and verification in one place.",
            "login_support_copy": "Your selected parking page, slot details, and booking journey stay in sync so you can continue without starting over."
            if login_from_booking
            else "Your parking activity, profile progress, and account reminders stay synced inside the dashboard.",
            "login_panel_eyebrow": "Continue to booking" if login_from_booking else "Account access",
            "login_panel_title": "Login to Continue" if login_from_booking else "Login",
            "login_panel_copy": "Use your email and password to return to your parking booking and finish the reservation flow."
            if login_from_booking
            else "Use your email and password to continue to your dashboard and upcoming reservations.",
            "login_route_label": "Next destination",
            "login_route_title": "Parking checkout" if login_from_booking else "Your dashboard",
            "login_route_copy": "After sign in, ParkEase will reopen the booking flow you came from."
            if login_from_booking
            else "After sign in, your dashboard, bookings, and account alerts will be ready instantly.",
            "login_meta_hint": "We will keep your place in the booking flow and send you back right after login."
            if login_from_booking
            else "Your recent bookings and verification reminders will be available right after sign in.",
            "login_submit_label": "Login & Continue Booking" if login_from_booking else "Login to ParkEase",
            "login_promo_label": "Quick note" if login_from_booking else "Quick note",
            "login_promo_title": "Need an account first? Sign up and come straight back to this booking."
            if login_from_booking
            else "New here? You can create an account in under a minute.",
            "login_promo_copy": "Create your account once, then return to the same parking page with booking, profile, and payment details ready to go."
            if login_from_booking
            else "Sign up once, then manage lots, bookings, and profile details from the same workspace.",
        }
    )
    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""

        user = UserAccount.objects.filter(email__iexact=email, password=password, status="active").first()
        if user:
            request.session["user_id"] = user.user_id
            request.session.pop("admin_id", None)
            if not user.email_verified:
                _send_verification_email(user, request)
            _send_login_notification(user)
            return redirect(next_url if next_url != "/admin-dashboard/" else "/dashboard/")

        admin_user = AdminAccount.objects.filter(email__iexact=email, password=password).first()
        if admin_user:
            request.session["admin_id"] = admin_user.admin_id
            request.session.pop("user_id", None)
            return redirect(next_url if next_url != "/dashboard/" else "/admin-dashboard/")

        context.update(
            {
                "email": email,
                "login_error": "Invalid email or password. Please check your details and try again.",
            }
        )
    return render(request, "parking/login.html", context)


def logout_view(request):
    request.session.pop("user_id", None)
    request.session.pop("admin_id", None)
    messages.success(request, "You have been logged out.")
    return redirect("/")


def signup_view(request):
    context = _base_context()
    next_url = _safe_next_url(request.POST.get("next") or request.GET.get("next"), "/dashboard/")
    context["next_url"] = next_url
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        email = (request.POST.get("email") or "").strip().lower()
        phone = (request.POST.get("phone") or "").strip()
        password = request.POST.get("password") or ""

        context.update(
            {
                "signup_name": name,
                "signup_email": email,
                "signup_phone": phone,
            }
        )

        if not all([name, email, phone, password]):
            context["signup_error"] = "Please fill in all required fields."
            return render(request, "parking/signup.html", context)

        if UserAccount.objects.filter(email__iexact=email).exists():
            context["signup_error"] = "An account with this email already exists."
            return render(request, "parking/signup.html", context)

        user = UserAccount.objects.create(
            name=name,
            email=email,
            password=password,
            mobile_no=phone,
            role="user",
            email_verified=False,
            status="active",
        )
        _send_registration_success_email(user)
        _send_verification_email(user, request)
        request.session["user_id"] = user.user_id
        request.session.pop("admin_id", None)
        return redirect(next_url if next_url != "/admin-dashboard/" else "/dashboard/")
    return render(request, "parking/signup.html", context)


def verify_email_view(request, token):
    try:
        payload = signing.loads(token, salt="parking-email-verify", max_age=60 * 60 * 24 * 7)
    except SignatureExpired:
        messages.error(request, "Verification link expired. Please login again to receive a new one.")
        return redirect("/login/")
    except BadSignature:
        messages.error(request, "Invalid verification link.")
        return redirect("/login/")

    user = UserAccount.objects.filter(user_id=payload.get("user_id"), email__iexact=payload.get("email", "")).first()
    if user is None:
        messages.error(request, "Verification user not found.")
        return redirect("/login/")

    if not user.email_verified:
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        Notification.objects.create(
            user=user,
            message="Your email address has been verified successfully.",
            notification_type="alert",
            sent_date=timezone.now(),
        )
        messages.success(request, "Email verified successfully. You can now receive booking confirmation emails.")
    else:
        messages.info(request, "Your email is already verified.")
    return redirect("/dashboard/")


def resend_verification_view(request):
    user = _current_user(request)
    if user is None:
        messages.error(request, "Please login first to resend verification email.")
        return redirect("/login/")
    if user.email_verified:
        messages.info(request, "Your email is already verified.")
        return redirect(request.GET.get("next") or "/profile/")

    _send_verification_email(user, request)
    messages.success(request, "Verification email sent again. Please check your inbox or spam folder.")
    return redirect(request.GET.get("next") or "/profile/")


def forgot_password_view(request):
    context = _base_context()
    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        context["email"] = email
        user = UserAccount.objects.filter(email__iexact=email).first()
        if user:
            _send_password_reset_email(user, request)
            Notification.objects.create(
                user=user,
                message="A password reset link was sent to your email address.",
                notification_type="alert",
                sent_date=timezone.now(),
            )
        messages.success(request, "If this email is registered, a password reset link has been sent.")
        return redirect("/login/")
    return render(request, "parking/forgot_password.html", context)


def reset_password_view(request, token):
    context = _base_context()
    context["token"] = token
    try:
        payload = signing.loads(token, salt="parking-password-reset", max_age=60 * 60)
    except SignatureExpired:
        messages.error(request, "Password reset link expired. Please request a new one.")
        return redirect("/forgot-password/")
    except BadSignature:
        messages.error(request, "Invalid password reset link.")
        return redirect("/forgot-password/")

    user = UserAccount.objects.filter(user_id=payload.get("user_id"), email__iexact=payload.get("email", "")).first()
    if user is None:
        messages.error(request, "Password reset user not found.")
        return redirect("/forgot-password/")

    if request.method == "POST":
        password = request.POST.get("password") or ""
        confirm_password = request.POST.get("confirm_password") or ""
        if len(password) < 4:
            context["reset_error"] = "Password must be at least 4 characters long."
            return render(request, "parking/reset_password.html", context)
        if password != confirm_password:
            context["reset_error"] = "Passwords do not match."
            return render(request, "parking/reset_password.html", context)

        user.password = password
        user.save(update_fields=["password"])
        Notification.objects.create(
            user=user,
            message="Your password was reset successfully.",
            notification_type="alert",
            sent_date=timezone.now(),
        )
        messages.success(request, "Password reset successful. Please login with your new password.")
        return redirect("/login/")

    return render(request, "parking/reset_password.html", context)


def profile(request):
    context = _base_context()
    user = _current_user(request)
    if request.session.get("user_id") is None or user is None:
        messages.error(request, "Please login to view your profile.")
        return redirect("/login/")

    _create_expiry_alerts_for_user(user)
    profile_form = _profile_form_data(user)

    if request.method == "POST" and request.POST.get("action") == "update_profile":
        profile_form = _profile_form_data(user, request.POST)
        submitted_name = profile_form["name"].strip()
        submitted_email = profile_form["email"].strip().lower()
        submitted_mobile = profile_form["mobile_no"].strip()

        if not submitted_name or not submitted_email or not submitted_mobile:
            messages.error(request, "Name, email, and phone number are required to update your profile.")
        elif UserAccount.objects.exclude(user_id=user.user_id).filter(email__iexact=submitted_email).exists():
            messages.error(request, "That email is already linked to another account.")
        else:
            updated_fields = []
            email_changed = submitted_email != (user.email or "").strip().lower()

            if submitted_name != user.name:
                user.name = submitted_name
                updated_fields.append("name")
            if submitted_mobile != user.mobile_no:
                user.mobile_no = submitted_mobile
                updated_fields.append("mobile_no")
            if email_changed:
                user.email = submitted_email
                user.email_verified = False
                updated_fields.extend(["email", "email_verified"])

            if updated_fields:
                user.save(update_fields=updated_fields)
                Notification.objects.create(
                    user=user,
                    message="Your profile details were updated successfully.",
                    notification_type="alert",
                    sent_date=timezone.now(),
                )
                if email_changed:
                    _send_verification_email(user, request)
                    messages.success(request, "Profile updated. Please verify your new email address from the link we sent.")
                else:
                    messages.success(request, "Profile updated successfully.")
                return redirect("/profile/#edit-profile")

            messages.info(request, "No profile changes detected.")
            return redirect("/profile/#edit-profile")

    context.update(_user_workspace_context(user))
    context["profile_form"] = profile_form
    return render(request, "parking/profile.html", context)


def not_found(request, exception=None):
    context = _base_context()
    return render(request, "parking/not_found.html", context, status=404)


def parking_availability(request, parking_id: str):
    parking = ParkingLot.objects.filter(parking_lot_id=parking_id).first()
    if parking is None:
        raise Http404("Parking not found")
    available_slots = _available_slots(parking)
    schedule_date = request.GET.get("date") or timezone.localdate().isoformat()
    start_time = request.GET.get("start_time") or ""
    duration = request.GET.get("duration") or "1"
    requested_start, requested_end = _requested_booking_window(schedule_date, start_time, duration)
    slot_options = _available_slot_choices(
        parking,
        schedule_date=schedule_date,
        requested_start=requested_start,
        requested_end=requested_end,
    )
    slot_rows = _slot_map_rows(
        parking,
        schedule_date=schedule_date,
        requested_start=requested_start,
        requested_end=requested_end,
    )
    slot_timing_summary = _slot_timing_summary(slot_rows)
    occupied_slots = parking.total_slots - available_slots
    availability_pct = 0
    if parking.total_slots:
        availability_pct = (available_slots / parking.total_slots) * 100
    slot_schedule_date = _coerce_schedule_date(schedule_date)
    return JsonResponse(
        {
            "available_slots": available_slots,
            "occupied_slots": occupied_slots,
            "total_slots": parking.total_slots,
            "availability_pct": round(availability_pct, 1),
            "slot_options": slot_options,
            "slot_map_rows": slot_rows,
            "slot_timing_summary": slot_timing_summary,
            "slot_schedule_date_label": slot_schedule_date.strftime("%d %b %Y"),
            "parking_type": _parking_type_for_lot(parking),
            "level_options": _level_options(slot_rows) if _parking_type_for_lot(parking) == "multi-level" else [],
        }
    )
