from django.contrib import admin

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


@admin.register(UserAccount)
class UserAccountAdmin(admin.ModelAdmin):
    list_display = ("user_id", "name", "email", "role", "status", "created_at")
    search_fields = ("name", "email", "mobile_no")
    list_filter = ("role", "status", "created_at")


@admin.register(AdminAccount)
class AdminAccountAdmin(admin.ModelAdmin):
    list_display = ("admin_id", "admin_name", "email")
    search_fields = ("admin_name", "email")


@admin.register(ParkingLot)
class ParkingLotAdmin(admin.ModelAdmin):
    list_display = ("parking_lot_id", "lot_name", "location", "total_slots", "available_slots", "status")
    search_fields = ("lot_name", "location")
    list_filter = ("status",)


@admin.register(ParkingSlot)
class ParkingSlotAdmin(admin.ModelAdmin):
    list_display = ("slot_id", "parking_lot", "slot_number", "slot_type", "availability_status")
    search_fields = ("slot_number", "parking_lot__lot_name")
    list_filter = ("slot_type", "availability_status")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("reservation_id", "user", "slot", "reservation_type", "start_time", "end_time", "reservation_status")
    search_fields = ("user__email", "slot__slot_number", "slot__parking_lot__lot_name")
    list_filter = ("reservation_type", "reservation_status")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("payment_id", "reservation", "amount", "payment_method", "payment_status", "payment_date")
    search_fields = ("reservation__reservation_id",)
    list_filter = ("payment_method", "payment_status", "payment_date")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("notification_id", "notification_type", "sent_date", "user", "admin")
    search_fields = ("message", "user__email", "admin__email")
    list_filter = ("notification_type", "sent_date")


@admin.register(AnalyticsReport)
class AnalyticsReportAdmin(admin.ModelAdmin):
    list_display = ("report_id", "parking_lot", "total_revenue", "peak_hours", "generated_date")
    search_fields = ("parking_lot__lot_name",)
    list_filter = ("generated_date",)
