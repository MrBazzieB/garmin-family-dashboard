"""The fixed date route tests build relative dates from. With the real clock
a run straddling midnight could seed rows for one day and query another."""

from datetime import date

TODAY = date(2026, 8, 12)  # a Wednesday
