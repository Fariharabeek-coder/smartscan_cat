# SmartScan for Examination

CAT front-page scanning and mark management for Kings College of Engineering.

## Install (VS Code, Windows)

1. Install **Python 3.11 or newer** (tick "Add to PATH"), **MySQL Server 8** (remember the root password)
   and **VS Code** with the Python extension.
2. No API key is needed. Sheets are read on your own computer.
3. The internet is needed only for `pip install`.
4. Unzip, then in VS Code: File > Open Folder > `smartscan_cat`.
5. Terminal > New Terminal:

       python -m venv .venv
       .venv\Scripts\activate
       pip install -r requirements.txt
       python setup_db.py
       python app.py

   If activation is blocked in PowerShell, run
   `Set-ExecutionPolicy -Scope Process RemoteSigned` first.
   On macOS or Linux use `source .venv/bin/activate`.

6. Open http://127.0.0.1:5000. Student portal: http://127.0.0.1:5000/portal/

`setup_db.py` asks for the MySQL password, writes `.env`, creates the `smartscan_cat`
database and tables, and creates your admin account. `database/schema.sql` has the same tables as SQL.

### Phone camera on the same Wi-Fi
Add `HOST='0.0.0.0'` and `COOKIE_SECURE='1'` to `.env`, run `python app.py --https`, open
`https://<your-laptop-IP>:5000` on the phone and accept the self-signed certificate warning.
This is for demos. For real college use, put it behind a production server (for example
`waitress`) and a proper HTTPS certificate.

## Daily use
1. **Exam Management**: create the exam and check the question maximums.
2. **Student Management**: import students from Excel, then generate access codes.
3. **Scan** or **Upload**, confirm the preview, then check every value on the verification screen.
4. **Approve and save**, then **Results > Publish**.

## Marking rules built in
- Part B & C: "Max" is for the whole sub-question; (i) + (ii) cannot exceed it.
- (a)/(b) are either/or (can be switched off per exam).
- A blank cell means "not attempted". An unreadable cell blocks saving until you fix it.
- A total that differs from the handwritten one needs your tick before saving.
- Result status shows "Pass" at 50% or more. Change this in `templates/student_portal.html`
  if your regulation differs.

## Limits to know
- Cell positions were measured from **one** front-page photo (`services/layout.py`). Test with more
  sheets before relying on it, and always photograph the whole page, flat and sharp.
- Local reading is weaker than a person. On the one sample sheet some values were wrong or left
  unreadable, and nothing on screen marks which ones, so check every value.
- `AI_MODE='gemini'` in `.env` (with `GEMINI_API_KEY`) sends page images to Google. Keep the default
  `local` unless your college has approved that.
- No OCR is 100% accurate. Verification is mandatory by design.
- Login attempt limits are kept in memory, so they reset on restart.
- Uploaded sheets are stored in `uploads/`; back it up together with MySQL.

## Tests
Use an empty throwaway database (the tests drop its tables):

    set TEST_DATABASE_URL=mysql+pymysql://root:PASSWORD@127.0.0.1/smartscan_test
    set TEST_SHEET=C:\path\to\front_page.jpg
    pytest tests

`TEST_SHEET` is optional. In PowerShell use `$env:TEST_DATABASE_URL="..."`.
