from django.contrib import admin

from .models import (
    BusinessCalendar,
    SLAPolicy,
    Ticket,
    TicketAssignmentRule,
    TicketType,
)

admin.site.register(BusinessCalendar)
admin.site.register(SLAPolicy)
admin.site.register(TicketType)
admin.site.register(TicketAssignmentRule)
admin.site.register(Ticket)
