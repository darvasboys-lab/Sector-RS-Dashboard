# Trinity Pocket iOS (Scriptable Widget)

Free, zero-signing iPhone Home Screen & Lock Screen companion widget for Udit's Trinity Momentum V2.0 account. Uses the existing read-only HTTPS endpoints—no server deployment, no Mac/Xcode, and no Apple Developer fee required.

## What it shows
- **Medium Widget (4×2, recommended):** `TODAY` & `TOTAL` cash-flow-adjusted account returns, `BREADTH` (or `GIFT NIFTY` off-hours), 3-dot EMA `HEALTH` indicator, priority red `EMA ↓` warning banner if any holding touches/breaks its active EMA, and all 3 open holdings at once.
- **Small Widget (2×2):** `TODAY` return, 3-dot EMA `HEALTH`, 3 open holdings, and Breadth/GIFT footer.
- **Lock Screen Widget (`accessoryRectangular`):** `TODAY`, `TOTAL`, and Breadth (or active EMA alert).
- **Privacy mode:** Toggle logo-only display from the Scriptable app menu.
- **Tap action:** Opens your HTTPS Trinity dashboard in Safari.

## 2-minute iPhone setup
1. Install the free **Scriptable** app from the iOS App Store.
2. Open Scriptable → tap **+** (top right) → paste the contents of `trinity_pocket_widget.js` → name it **Trinity Pocket**.
3. Tap **Play (▶)** inside Scriptable → choose **Connect & Sign in as Udit** → enter your HTTPS Trinity URL and password/PIN.
   - Your password is sent once to `/api/trinity-v2/auth/login` and is **never saved**. Only the isolated 7-day `__Host-trinity` session cookie is stored in iOS Keychain.
4. Long-press your iPhone Home Screen → **+** → search **Scriptable** → choose **Medium** (or **Small**) → **Add Widget**.
5. Long-press the new widget → **Edit Widget** → set **Script** to **Trinity Pocket**.

## Local verification
```bash
node ios-pocket/test_trinity_pocket_widget.js
```
