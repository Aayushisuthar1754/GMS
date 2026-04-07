from datetime import datetime, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from parking.data import MOCK_BOOKINGS, MOCK_USER, PARKING_LOTS
from parking.models import (
    AdminAccount,
    AnalyticsReport,
    Notification,
    ParkingLot,
    ParkingSlot,
    Payment,
    Reservation,
    UserAccount,
)


class Command(BaseCommand):
    help = "Seed demo data for Smart Parking Finder"

    @staticmethod
    def _parking_type(lot: dict) -> str:
        return (lot.get("type") or "covered").strip().lower()

    @classmethod
    def _slot_prefixes(cls, lot: dict) -> list[str]:
        total_slots = max(1, int(lot["total_slots"]))
        parking_type = cls._parking_type(lot)
        if parking_type == "multi-level":
            level_count = min(5, max(3, (total_slots + 59) // 60))
            prefixes = ["A", "B", "C", "L4", "L5"]
            return prefixes[:level_count]

        row_count = min(26, max(4, (total_slots + 17) // 18))
        return [chr(65 + index) for index in range(row_count)]

    @classmethod
    def _slot_type_for_index(cls, parking_type: str, index: int) -> str:
        if parking_type == "open":
            if index % 18 == 0:
                return "ev"
            if index % 25 == 0:
                return "handicap"
            return "regular"

        if parking_type == "multi-level":
            if index % 14 == 0:
                return "ev"
            if index % 21 == 0:
                return "handicap"
            return "regular"

        if index % 16 == 0:
            return "ev"
        if index % 24 == 0:
            return "handicap"
        return "regular"

    @classmethod
    def _build_slot_layout(cls, lot: dict) -> list[tuple[str, str, str]]:
        total_slots = max(1, int(lot["total_slots"]))
        available_slots = max(0, min(int(lot["available_slots"]), total_slots))
        parking_type = cls._parking_type(lot)
        prefixes = cls._slot_prefixes(lot)
        prefix_count = len(prefixes)
        layout = []

        for index in range(total_slots):
            prefix = prefixes[index % prefix_count]
            slot_number = f"{prefix}-{(index // prefix_count) + 1}"
            slot_type = cls._slot_type_for_index(parking_type, index)
            availability_status = "available" if index < available_slots else "occupied"
            layout.append((slot_number, slot_type, availability_status))

        return layout

    def handle(self, *args, **options):
        admin, _ = AdminAccount.objects.get_or_create(
            email="aayushisuthar1754@gmail.com",
            defaults={"admin_name": "Admin", "password": "aayushi"},
        )
        if admin.password != "aayushi":
            admin.password = "aayushi"
            admin.save(update_fields=["password"])

        user, _ = UserAccount.objects.get_or_create(
            email=MOCK_USER["email"],
            defaults={
                "name": MOCK_USER["name"],
                "password": "demo123",
                "mobile_no": MOCK_USER["phone"],
                "role": "user",
                "status": "active",
            },
        )

        lot_map = {}
        for lot in PARKING_LOTS:
            lot_obj, created = ParkingLot.objects.get_or_create(
                lot_name=lot["name"],
                defaults={
                    "location": f'{lot["city"]}, {lot["address"]}',
                    "price_per_hour": lot["price_per_hour"],
                    "total_slots": lot["total_slots"],
                    "available_slots": lot["available_slots"],
                    "created_by": admin,
                    "status": "active",
                    "operating_hours": lot["operating_hours"],
                    "image_url": lot["image"],
                },
            )
            if not created:
                lot_obj.location = f'{lot["city"]}, {lot["address"]}'
                lot_obj.price_per_hour = lot["price_per_hour"]
                lot_obj.total_slots = lot["total_slots"]
                lot_obj.available_slots = lot["available_slots"]
                lot_obj.operating_hours = lot["operating_hours"]
                lot_obj.image_url = lot["image"]
                lot_obj.save(
                    update_fields=[
                        "location",
                        "price_per_hour",
                        "total_slots",
                        "available_slots",
                        "operating_hours",
                        "image_url",
                    ]
            )
            lot_map[lot["id"]] = lot_obj

            slot_layout = self._build_slot_layout(lot)
            slot_numbers_to_keep = {slot_number for slot_number, _, _ in slot_layout}
            existing_slots = {slot.slot_number: slot for slot in lot_obj.slots.all()}
            for slot_number, slot_type, availability_status in slot_layout:
                slot = existing_slots.get(slot_number)
                if slot is None:
                    ParkingSlot.objects.create(
                        parking_lot=lot_obj,
                        slot_number=slot_number,
                        slot_type=slot_type,
                        availability_status=availability_status,
                    )
                    continue
                slot.slot_type = slot_type
                if not slot.reservations.exists():
                    slot.availability_status = availability_status
                slot.save(update_fields=["slot_type", "availability_status"])

            for slot_number, slot in existing_slots.items():
                if slot_number in slot_numbers_to_keep:
                    continue
                if slot.reservations.exists():
                    continue
                slot.delete()

        for booking in MOCK_BOOKINGS:
            lot_obj = lot_map.get(booking["parking_lot_id"])
            if not lot_obj:
                continue
            slot = lot_obj.slots.first()
            if not slot:
                continue

            start = datetime.strptime(booking["date"], "%Y-%m-%d")
            start_time = timezone.make_aware(start) + timedelta(hours=10)
            end_time = start_time + timedelta(hours=booking["duration"])

            reservation, _ = Reservation.objects.get_or_create(
                user=user,
                slot=slot,
                start_time=start_time,
                end_time=end_time,
                defaults={
                    "reservation_type": "hourly",
                    "reservation_status": "confirmed" if booking["status"] != "cancelled" else "cancelled",
                },
            )

            Payment.objects.get_or_create(
                reservation=reservation,
                defaults={
                    "amount": booking["total_price"],
                    "payment_method": "card",
                    "payment_status": "success",
                    "payment_date": timezone.now(),
                },
            )

            if reservation.reservation_status == "confirmed":
                slot.availability_status = "occupied"
                slot.save(update_fields=["availability_status"])

        Notification.objects.get_or_create(
            message="Welcome to ParkEase!",
            notification_type="alert",
            sent_date=timezone.now(),
            user=user,
        )

        for lot in ParkingLot.objects.all():
            lot.available_slots = lot.slots.filter(availability_status="available").count()
            lot.save(update_fields=["available_slots"])
            AnalyticsReport.objects.get_or_create(
                parking_lot=lot,
                defaults={
                    "total_revenue": 50000,
                    "peak_hours": "6 PM - 9 PM",
                    "generated_date": timezone.now(),
                },
            )

        self.stdout.write(self.style.SUCCESS("Seed data created/updated."))
