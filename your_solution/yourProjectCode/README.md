# trip_team: הקוד של הצוות

חבילת Python (`trip_team/`) שבנויה על LangGraph: סוכן הנסיעות (`agents/travel_agent.py`), שני סוכנים מתמחים (`agents/logistics.py`, `agents/itinerary.py`) ומנוע חוקים בקוד (`rules_engine.py`, לא סוכן). הפרומפטים ב-`trip_team/prompts/`.

## התקנה
Windows / PowerShell, Python 3.12, מתוך התיקייה הזאת:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

יוצרים קובץ `.env` בתיקייה הזאת (הוא ב-`.gitignore` ולא עולה לריפו) עם שני משתנים:

```
ANTHROPIC_API_KEY=
TRIP_LLM=
```

- `ANTHROPIC_API_KEY`: חובה להרצות חיות (`run`, `agent`, `stage1`).
- `TRIP_LLM`: לא חובה. ריק = `anthropic:claude-sonnet-5-5`. אפשר למשל `anthropic:claude-haiku-5-5`.

## איך מריצים
1. `python -m trip_team run --all` מריץ את הצוות על s1 עד s4 וכותב ל-`../outputs/` תוכנית ו-trace לכל תרחיש (אפשר גם `run s2`). שימו לב: זה דורס את הקבצים שהוגשו.
2. `python ../../instructions_and_data/selfValidationTool/validate.py ../outputs` בודק את התוצרים.
3. `python -m trip_team screen --all` מציג את סינון היעדים של מנוע החוקים, בלי LLM.
4. `python -m trip_team stage1 s2 s3` מריץ את הסוכן היחיד של שלב 1.
5. `python -m trip_team agent logistics --input F --output F` מריץ סוכן אחד לבד, ו-`python -m trip_team check --input F --output F` בודק את הפלט שלו במנוע החוקים (שלב 3).

## בדיקות
```powershell
pytest -q
python -m trip_team.secrets_check
python -m trip_team.docs_check
```
הבדיקות לא פונות לרשת: הסוכנים מוחלפים ב-stubs. `secrets_check` מחפש מפתחות API בקבצים שב-git. `docs_check` משווה את הכותרות של קבצי השלבים לתבניות (`--final` לפני הגשה).

## על השחזור
הקבצים ב-`your_solution/outputs/` נוצרו מהרצה אחת של `python -m trip_team run --all` עם `claude-sonnet-5-5`. במודלים שלא מקבלים שליטה על temperature (למשל `claude-sonnet-5-5` ו-`claude-haiku-5-5`), הקוד לא שולח temperature, ולכן הרצה חוזרת לא תיתן בדיוק אותו פלט. מנוע החוקים, התקציב והמסמכים הם קוד דטרמיניסטי, אז כל הרצה עדיין נבדקת באותם חוקים.
