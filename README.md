# Duka AI

WhatsApp AI assistant for small businesses in Kenya.

## Step 1: run locally

1. Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   .venv/Scripts/activate   # Windows
   # source .venv/bin/activate  # macOS/Linux
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and fill in your keys (not needed for Step 1).

3. Start the server:

   ```bash
   uvicorn main:app --reload
   ```

4. Open http://127.0.0.1:8000/ in your browser. You should see "Hello from Duka AI!".

## Deploy to Render

1. Push this project to a GitHub repository.
2. In Render, create a new Web Service from the repository.
3. Render reads `render.yaml`. Set all secret env vars in the Render dashboard.
4. Set `DARAJA_CALLBACK_URL` to `https://YOUR-APP.onrender.com/mpesa/callback?token=YOUR-TOKEN`.
5. In Meta, set the webhook URL to `https://YOUR-APP.onrender.com/webhook`.
6. Run `schema.sql` in your Supabase SQL editor.

## Extra features (switch on per business)

Each business has its own switches in the `businesses` table. All are off by default.

- **Daily sales summary:** set `daily_summary_enabled = true` and `daily_summary_time = '19:00'` (Kenya time). The bot sends the owner today's orders, paid total, pending orders, and new bookings once a day.
- **Booking reminders:** set `booking_reminders_enabled = true`. The bot sends a reminder one day before and two hours before a booking when the booking time can be read (for example `2026-12-23 14:00` or `tomorrow at 2pm`).
- **Price list with photos:** set `price_list_photos_enabled = true` and add rows to `products` with `photo_url`. When a customer asks for prices, the bot sends each product with its photo.
- **Offers to past customers:** set `offers_enabled = true`. Customers opt in by sending `SEND ME OFFERS` and opt out with `STOP OFFERS`. The owner sends `OFFER: your message` from the owner phone. `offers_monthly_limit` controls how many offers each business can send per month (default 1).

The scheduler runs inside the app every minute. Set `SCHEDULER_ENABLED=false` only if you want to turn it off. If you created your database before these features, re-run `schema.sql` to add the new columns.

## Owner WhatsApp commands

The owner can run four commands from the owner phone. Only the phone in `businesses.owner_phone` can use them. Other customers get normal answers.

- `FAILURES` lists the 10 newest failed WhatsApp sends: short ID, number, reason, and time.
- `ORDERS` lists the 10 newest orders: short ID, status, customer phone, amount, and details.
- `PAID <id>` marks an order paid. `CANCEL <id>` marks it cancelled. Use the first 8 characters of the order ID. The ID must match one order among the 50 newest.
- A missing ID, an unknown ID, or an ID that matches more than one order gets a clear reply. Sending `PAID` on an order that is already paid does not change it.

These commands need the `failed_messages` table from the latest `schema.sql`. Run it again in Supabase if you added commands before that table existed.

### Run jobs from outside Render (free plan)

On the Render free plan, the web service sleeps when it has no traffic. The in-app scheduler also stops while the service sleeps. To run due daily summaries and booking reminders on time, call the protected endpoint `/jobs/run` from an external cron.

1. Set `JOBS_RUN_TOKEN` to a long random string in the Render dashboard. The endpoint returns 503 when this value is missing, and 403 when the `X-Jobs-Token` header is missing or wrong.
2. `render.yaml` includes a Render Cron Job named `duka-ai-jobs`. It runs every 10 minutes in UTC (`*/10 * * * *`). It runs `python run_jobs.py`, which sends:

   ```bash
   curl -X POST "https://YOUR-APP.onrender.com/jobs/run" \
     -H "X-Jobs-Token: YOUR_JOBS_RUN_TOKEN"
   ```

   The cron job copies `JOBS_RUN_TOKEN` from the `duka-ai` web service. If your web URL is not `https://duka-ai.onrender.com`, change `APP_BASE_URL` in the cron job settings in Render. Render Cron Jobs need a paid plan (minimum $1 per month).
3. If you use another cron service instead, like cron-job.org, add a job that runs every 5 to 15 minutes with the same URL method and `X-Jobs-Token` header.
4. Every POST wakes the sleeping service and runs the due jobs. The reply is JSON with the business IDs that got a daily summary, the booking reminders that were sent, and any job that failed.

The jobs are safe to call often. A daily summary is sent only once per Kenya date, and each booking reminder is marked after it is sent. Keep `SCHEDULER_ENABLED=true` so jobs also run while the service is awake.

## Final checklist

- [ ] All env vars set in Render.
- [ ] Webhook verified in Meta.
- [ ] Supabase schema applied.
- [ ] `python -m unittest discover -s tests` passes.
- [ ] STK Push tested in Daraja sandbox.
- [ ] Owner phone set in the `businesses` table.
- [ ] M-Pesa callback token matches the URL.
