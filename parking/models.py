from django.db import models


class UserAccount(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("inactive", "Inactive"),
    ]
    ROLE_CHOICES = [
        ("user", "User"),
        ("admin", "Admin"),
    ]

    user_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)
    mobile_no = models.CharField(max_length=20)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="user")
    email_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")

    class Meta:
        db_table = "user_table"

    def __str__(self) -> str:
        return f"{self.name} ({self.email})"


class AdminAccount(models.Model):
    admin_id = models.AutoField(primary_key=True)
    admin_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)

    class Meta:
        db_table = "admin_table"

    def __str__(self) -> str:
        return f"{self.admin_name} ({self.email})"


class ParkingLot(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("inactive", "Inactive"),
    ]

    parking_lot_id = models.AutoField(primary_key=True)
    lot_name = models.CharField(max_length=255)
    location = models.CharField(max_length=300)
    price_per_hour = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total_slots = models.IntegerField()
    created_by = models.ForeignKey(AdminAccount, on_delete=models.PROTECT, related_name="parking_lots")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    available_slots = models.IntegerField()
    operating_hours = models.CharField(max_length=120, default="24/7")
    image_url = models.URLField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "parking_lot"

    def __str__(self) -> str:
        return self.lot_name


class ParkingSlot(models.Model):
    STATUS_CHOICES = [
        ("available", "Available"),
        ("occupied", "Occupied"),
    ]
    SLOT_TYPE_CHOICES = [
        ("regular", "Regular"),
        ("ev", "EV"),
        ("handicap", "Handicap"),
    ]

    slot_id = models.AutoField(primary_key=True)
    parking_lot = models.ForeignKey(ParkingLot, on_delete=models.CASCADE, related_name="slots")
    slot_number = models.CharField(max_length=50)
    slot_type = models.CharField(max_length=20, choices=SLOT_TYPE_CHOICES, default="regular")
    availability_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="available")

    class Meta:
        db_table = "parking_slot"

    def __str__(self) -> str:
        return f"{self.parking_lot.lot_name} - {self.slot_number}"


class Reservation(models.Model):
    STATUS_CHOICES = [
        ("confirmed", "Confirmed"),
        ("cancelled", "Cancelled"),
    ]
    TYPE_CHOICES = [
        ("hourly", "Hourly"),
        ("daily", "Daily"),
        ("monthly", "Monthly"),
    ]

    reservation_id = models.AutoField(primary_key=True)
    user = models.ForeignKey(UserAccount, on_delete=models.CASCADE, related_name="reservations")
    slot = models.ForeignKey(ParkingSlot, on_delete=models.PROTECT, related_name="reservations")
    reservation_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    vehicle_number = models.CharField(max_length=30, blank=True, default="")
    vehicle_model = models.CharField(max_length=120, blank=True, default="")
    reservation_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="confirmed")
    expiry_alert_sent = models.BooleanField(default=False)

    class Meta:
        db_table = "reservation"

    def __str__(self) -> str:
        return f"Reservation {self.reservation_id}"


class Payment(models.Model):
    STATUS_CHOICES = [
        ("success", "Success"),
        ("pending", "Pending"),
        ("failed", "Failed"),
    ]
    METHOD_CHOICES = [
        ("card", "Card"),
        ("wallet", "UPI / Wallet"),
        ("cod", "Cash Booking"),
    ]

    payment_id = models.AutoField(primary_key=True)
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    transaction_reference = models.CharField(max_length=120, blank=True, default="")
    payment_status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    payment_date = models.DateTimeField()

    class Meta:
        db_table = "payment"

    def __str__(self) -> str:
        return f"Payment {self.payment_id}"


class Notification(models.Model):
    TYPE_CHOICES = [
        ("alert", "Alert"),
        ("reminder", "Reminder"),
    ]

    notification_id = models.AutoField(primary_key=True)
    user = models.ForeignKey(UserAccount, on_delete=models.CASCADE, related_name="notifications", null=True, blank=True)
    admin = models.ForeignKey(AdminAccount, on_delete=models.CASCADE, related_name="notifications", null=True, blank=True)
    message = models.CharField(max_length=500)
    notification_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    sent_date = models.DateTimeField()

    class Meta:
        db_table = "notification"

    def __str__(self) -> str:
        return f"Notification {self.notification_id}"


class AnalyticsReport(models.Model):
    report_id = models.AutoField(primary_key=True)
    parking_lot = models.ForeignKey(ParkingLot, on_delete=models.CASCADE, related_name="reports")
    total_revenue = models.DecimalField(max_digits=12, decimal_places=2)
    peak_hours = models.CharField(max_length=120)
    generated_date = models.DateTimeField()

    class Meta:
        db_table = "analytics_report"

    def __str__(self) -> str:
        return f"Report {self.report_id}"
