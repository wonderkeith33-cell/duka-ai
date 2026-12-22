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

## Final checklist

- [ ] All env vars set in Render.
- [ ] Webhook verified in Meta.
- [ ] Supabase schema applied.
- [ ] `python -m unittest discover -s tests` passes.
- [ ] STK Push tested in Daraja sandbox.
- [ ] Owner phone set in the `businesses` table.
- [ ] M-Pesa callback token matches the URL.
