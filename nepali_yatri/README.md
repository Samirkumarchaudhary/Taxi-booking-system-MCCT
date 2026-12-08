# Nepali Yatri - Taxi Booking System

A desktop taxi booking app written in Python. It uses Tkinter for the screens and SQLite for storage,
so there is nothing to install apart from Python 3.8+.

## Run it

```
python main.py
```

The first run creates `taxi_booking.db` and fills it with demo data. Delete the file if you want to start fresh.

## Run the tests

```
python test_system.py
```

## Demo accounts

| Role     | Username  | Password   |
|----------|-----------|------------|
| Admin    | admin     | admin123   |
| Driver   | driver1   | pass123    |
| Driver   | driver2   | pass123    |
| Customer | customer1 | pass123    |
| Customer | customer2 | pass123    |

## What each role can do

**Customer** - pick pickup and drop-off from Kathmandu valley places, see distance and fare before booking,
choose a vehicle type, cancel a ride while it is still Pending, rate a driver after a completed trip.

**Driver** - see pending requests (the list refreshes every 10 seconds), accept one ride at a time,
mark it completed, and see total earnings.

**Admin** - dashboard numbers, filter bookings by status, cancel a booking, disable or enable
customer and driver accounts, see driver ratings.

## Fares

`fare = base + km x rate`, never below the minimum fare, rounded to the nearest Rs 5.
Between 10pm and 5am a 20% night charge is added. Distance is estimated from the coordinates of the
two places (straight line x 1.3 to get close to road distance), so the user cannot type in a fake distance.

| Vehicle        | Base  | Per km | Minimum |
|----------------|-------|--------|---------|
| Mini Taxi      | Rs 80 | Rs 35  | Rs 150  |
| Standard Sedan | Rs 120| Rs 45  | Rs 200  |
| Comfort SUV    | Rs 180| Rs 65  | Rs 300  |

## Notes

- Passwords are stored as salted PBKDF2-SHA256 hashes (600,000 rounds), not plain text.
- Each login screen only accepts accounts of its own role.
- Locations and rates are at the top of `main.py` if you want to change them.
