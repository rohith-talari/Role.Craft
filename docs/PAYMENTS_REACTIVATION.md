# Re-Enabling Payment Plans Later

While RoleCraft is in its development / open-beta stage, all payment plans, usage caps, and Razorpay checkout flows are **cleanly paused** — nothing was deleted.

## What Is Stored Intact

- Database tables & existing rows: `subscription_plans` (`free`, `daily_pass` ₹50/day, `pro` ₹199/mo, `career_elite` ₹399/mo), `user_subscriptions`, `payment_transactions`, `payment_webhook_events`, `usage_records`.
- Services: `services/entitlement_service.py`, `services/payment_service.py`, `services/notification_service.py`.
- UI templates: `templates/pricing.html`, Razorpay Checkout modal, billing & usage sections in `templates/account.html`.
- Routes: `/pricing`, `/api/plans`, `/api/payments/create-order`, `/api/payments/verify`, `/api/subscription/cancel`, `/api/webhooks/razorpay`.

## How to Re-Activate Later (1 Flag)

Set the following environment variable in **Vercel → Project Settings → Environment Variables** (or `.env.local` for local testing), then redeploy:

```env
PAYMENTS_ENABLED=true
```

Also ensure your Razorpay keys are set before accepting live payments:

```env
RAZORPAY_KEY_ID=rzp_...
RAZORPAY_KEY_SECRET=...
RAZORPAY_WEBHOOK_SECRET=...
```

Once `PAYMENTS_ENABLED=true`, the **Plans** nav link, `/pricing` page, billing history, usage limits (`HTTP 402` upgrade modal), and Razorpay checkout immediately turn back on with zero code changes.
