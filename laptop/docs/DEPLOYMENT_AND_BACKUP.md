# Deployment and backup

Voice AI Care is a single Python file (`laptop/app.py`, standard library
only, Python 3.10+). It runs the same way on a clinic laptop and on a
small server.

## Run locally

1. Open the `laptop` folder.
2. Windows: run `setup.bat` once, then `run.bat`.
   Any OS: `python app.py`.
3. Open http://127.0.0.1:8765 and create your hospital account.
   There are no demo logins and no sample patients.

## Run on a server

- Copy `app.py` (plus `icon-192.png`, `icon-512.png` and the `voice/`
  recordings if you use them) to the server and run it as a service
  (for example a systemd unit) so it restarts on reboot.
- Put it behind HTTPS (for example Caddy or nginx as a reverse proxy)
  before giving the link to a clinic — patient data must not travel
  over plain HTTP on the internet.
- The live deployment is at https://voiceaicare.duckdns.org.

## Updating the server

1. Push the new `laptop/app.py` to GitHub first.
2. On the server, download the updated file over the old one, e.g.:

   ```bash
   sudo curl -sL https://raw.githubusercontent.com/satyampatelz/voice-ai-care/main/laptop/app.py -o /home/ubuntu/voice-ai-care/app.py
   sudo systemctl restart voicecare
   ```

   (Adjust the path and service name to your own server setup.)
3. Refresh the site and confirm the new version loads. Existing data in
   `voicecare.db` is kept — the app adds any new tables/columns itself.

Never put server passwords, provider keys or other secrets in this repo
or in update commands you share.

## Data and backups

Next to `app.py` the app keeps:

- `voicecare.db` — hospitals, staff, patients, messages, settings
  (including saved provider keys).
- `uploads/` — uploaded report files.
- `backups/` — automatic daily backup ZIPs (database + uploads);
  the latest 14 daily backups are kept. The doctor can also create a
  backup from Settings.

Treat all three as private medical data: never commit them to GitHub,
never share them in chat, and store any copy you take off the server
somewhere safe.

## Restoring a backup

1. Stop the app/service.
2. Keep a copy of the current `voicecare.db` and `uploads/` aside.
3. Unzip the chosen backup ZIP and put its `voicecare.db` and
   `uploads/` next to `app.py`, replacing the current ones.
4. Start the app/service again and log in to verify patients, reports
   and settings look right before telling the clinic it is back.

## Honest messaging status

Real SMS, WhatsApp and phone calls need a paid provider account
(Twilio/Exotel) with keys saved in Settings. Without provider keys,
messages are marked **Simulated** and voice calls run as a browser
test only — nothing reaches the patient's phone. Do not present
simulated messages as sent.
