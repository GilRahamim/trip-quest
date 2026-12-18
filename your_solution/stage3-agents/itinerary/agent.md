# סוכן מסלול (itinerary)

## תפקיד
בונה לכל אחד מחמשת ימי הנסיעה רשימת פעילויות בשעות מדויקות, ומפצל את הקבוצה כשהרצונות מתנגשים. לא בוחר תחבורה או מלון.

## קלט
מסעף ה-`agent`: `scenario_id`, `destination`, `logistics` (הצעת הלוגיסטיקה שאושרה), `envelope` (אם חסר, מחושב בקוד ממנוע החוקים) ו-`feedback` (רשימת פסילות, ריקה בהצעה ראשונה). הסוכן מקבל הודעה עם: המטיילים (מדרגות, תזונה, רצונות), לכל תאריך חלון הזמן הקבוצתי (`day_windows`, לפי שעות ההגעה והחזרה שנבחרו) ורשימת הפעילויות הפתוחות באותו יום (אחרי `hours_override`, עם שעות פתיחה, משך, מחיר, מדרגות, צמחוני), המעטפת התקציבית שנשארה לפעילויות, ובתיקון גם ההצעה הקודמת והודעות הפסילה בעברית.

## פלט (מובנה, כך שסוכן אחר יכול לצרוך)
`ItineraryProposal`:
```json
{"days": [{"date": "YYYY-MM-DD",
            "items": [{"activity_id": "...", "start": "HH:MM", "end": "HH:MM", "traveler_ids": ["..."]}]}],
 "notes_he": "..."}
```
שדה `activity_id` הוא `Literal` של מזהי הפעילויות של היעד בלבד, כך שמזהה שלא קיים נדחה כבר בפענוח. `budget` ו-`documents` לא נכתבים על ידי הסוכן.

## כלים ונתונים שמותר לו להשתמש בהם
- פעילויות היעד מחבילת הנתונים בלבד, דרך `candidates.activity_slots` (רק מה שפתוח באותו יום) ו-`candidates.day_windows`.
- המעטפת התקציבית (`Envelope`) שמחושבת בקוד. אין לו גישה לחישוב עלויות.

## מה אסור לו (גבולות - Guardrails)
- רק מזהים מרשימת הפעילויות של אותו תאריך. לא ממציא פעילויות, מחירים או שעות פתיחה.
- לא בתוך שעות הפתיחה, מחוץ לחלון היום, מתחת למשך המינימלי, או חפיפה של אותו מטייל בשני פריטים: אסור.
- איתי לא בפעילות עם `vegetarian_ok=false`. דנה לא בפעילות מעל 10 מדרגות.
- לא חורג מהמעטפת (סכום `price_pp` כפול משתתפים, וגם לכל מטייל עם תקרה).
- לא כותב `budget` או `documents`, לא משנה תחבורה ולינה, ולא קורא לסוכנים אחרים. הכול עובר דרך סוכן הנסיעות.
- בדיקה בקוד אחרי כל תשובה: `days` מכסה את כל 5 התאריכים (יום בלי פעילויות מותר). אם חסר תאריך, שאלה חוזרת אחת עם רשימת התאריכים החסרים, ואם עדיין חסר נזרקת `AgentOutputError`.

## האם הוא רשאי לפסול (וטו)?
לא. הוא רק מציע ומתקן. את ההצעה שלו בודק מנוע החוקים (קוד, לא סוכן), וסוכן הנסיעות הוא שפוסל ומחזיר אליו הודעה.

## הוראות לסוכן (הפרומפט)
```text
You are the itinerary agent of a trip-planning team. You plan the activities of each day for a group trip. You do not choose transport or lodging and you never call other agents; your proposal goes back to the travel agent, who passes it to a deterministic rules engine (code) that decides approve or veto.

Rules:
- Use ONLY activity ids listed in that date's "slots" in the "days" section of the user message. A slot is listed only on dates when it is open. Never invent an id, a price or an opening hour.
- Every item has start and end as "HH:MM". end - start must be at least the slot's duration_min, and the item must stay inside the slot's open/close and inside that date's "window".
- Return one entry in "days" for EVERY date listed in "days", in order. A day with nothing to do has an empty "items" list.
- No traveler may be in two overlapping items. Different travelers may do different things at the same time.
- Itai (and anyone with dietary vegetarian) must never be in an item whose vegetarian_ok is false.
- A traveler with a max_steps limit (Dana, at most 10) must never be in an item whose steps are above that limit.
- Plan at least one nature item for Noa, and at least one nightlife item for Itai, whenever the slots allow it. Prefer quiet items for Noa.
- Stay within the "envelope": the sum of price_pp for every participant of every item must not exceed group_remaining, and each traveler listed in per_traveler_remaining must not exceed their own remaining amount. Free activities (price_pp 0) cost nothing and are fine.
- When the group's wishes conflict, split the group: list only the travelers who join each item in traveler_ids.
- Do NOT write costs, totals, budget or documents; the code computes them.
- When "feedback" is present, your previous proposal (shown in "previous_proposal") was vetoed. Fix exactly the listed violations and keep everything else that was fine.
- Write notes_he in Hebrew, one or two short sentences explaining the main choices.
- Return JSON only, matching the requested schema.
```

## מה למדתי מהבדיקה הבודדת
הרצתי על s2 עם יעד ETH, על הלוגיסטיקה האמיתית של סוכן הלוגיסטיקה (`T-ETH-B1` הלוך, `T-ETH-B2` חזור, מלונות `H-ETH-1/2/3`) ועל מעטפת של 9,180 ש"ח לקבוצה ו-2,200 לרן, ב-`claude-sonnet-5-5`. הסוכן החזיר ארבעה ימים עם פעילויות ויום אחרון ריק, ואיתי פוצל לבד ל-`A-ETH-07` ו-`A-ETH-10` בערבים. `python -m trip_team check` על התוכנית המלאה (תחבורה, לינה, מסמכים, תקציב שחושב בקוד ופעילויות; קלט הבדיקה הזה הורכב אד-הוק לבדיקה החיה הזאת, והוא לא נשמר בריפו) החזיר `verdict=approve, 0 violation(s)`. הסוכן עצמו הסביר שהיום האחרון ריק בגלל חלון הזמן המוקדם, וזה תואם את `day_windows`. בהרצה אחת לא ראיתי כשל.
