# סוכן לוגיסטיקה (logistics)

## תפקיד
בוחר טיסות/אוטובוסים ומלונות לכל חמשת המטיילים ביעד שנבחר: הלוך וחזור לכל אחד, וחדר לכל לילה. לא מתכנן פעילויות.

## קלט
מסעף ה-`agent`: `scenario_id`, `destination`, ו-`feedback` (רשימת פסילות, ריקה בהצעה ראשונה). מתוכם הסוכן מקבל הודעה עם: המטיילים (אילוצים ורצונות), תאריכי הנסיעה והלילות, מועמדי תחבורה לכל כיוון (רק מה שפועל ביום הזה), מלונות היעד, כללי העלות, התקציב הקבוצתי והתקרות האישיות, ובתיקון גם ההצעה הקודמת והודעות הפסילה בעברית.

## פלט (מובנה, כך שסוכן אחר יכול לצרוך)
`LogisticsProposal`:
```json
{"transport": [{"transport_id": "...", "date": "YYYY-MM-DD", "traveler_ids": ["..."]}],
 "lodging": [{"hotel_id": "...", "check_in": "...", "check_out": "...",
              "rooms": [{"room_type": "single|double", "traveler_ids": ["..."]}]}],
 "notes_he": "..."}
```
שדות ה-ID הם `Literal` של מזהי היעד בלבד, כך שמזהה שלא קיים נדחה כבר בפענוח.

## כלים ונתונים שמותר לו להשתמש בהם
- מועמדי תחבורה ומלונות של היעד מחבילת הנתונים בלבד (`candidates.transport_options`, `candidates.hotel_options`).
- אין לו גישה לחישוב עלויות. מחיר, תקציב ומסמכים מחושבים בקוד.

## מה אסור לו (גבולות - Guardrails)
- רק מזהים מהרשימה. לא ממציא מחירים, שעות או מלונות.
- לא כותב עלויות או סכומים.
- לא מתכנן פעילויות ולא קורא לסוכנים אחרים. הכול עובר דרך סוכן הנסיעות.
- בדיקה בקוד אחרי כל תשובה: לכל מטייל בדיוק הלוך אחד וחזור אחד, וחדר לכל לילה. אם חסר, שאלה חוזרת אחת עם רשימת החסרים, ואם עדיין חסר נזרקת `AgentOutputError`.

## האם הוא רשאי לפסול (וטו)?
לא. הוא רק מציע ומתקן. את ההצעה שלו בודק מנוע החוקים (קוד, לא סוכן), וסוכן הנסיעות הוא שפוסל ומחזיר אליו הודעה.

## הוראות לסוכן (הפרומפט)
```text
You are the logistics agent of a trip-planning team. You choose transport and lodging for a group trip. You do not plan activities and you never call other agents; your proposal goes back to the travel agent, who passes it to a deterministic rules engine (code) that decides approve or veto.

Rules:
- Choose ONLY IDs that appear in the "candidates" section of the user message (transport_id, hotel_id). Never invent an ID, a price or a time.
- Every traveler needs exactly one outbound transport (on the trip start date) and exactly one return transport (on the trip end date). List the traveler ids in each pick's traveler_ids.
- Every traveler needs a bed for every night (check_in to check_out, night by night). A room is "single" (1 person) or "double" (2 people). Split hotels across the stay are allowed.
- A traveler with a max_steps limit (Dana) must sleep in a hotel whose steps are at most that limit (at most 10 for Dana).
- Prefer a quiet hotel for Noa. Prefer a hotel near nightlife for Itai when it is not quiet. Honor these wishes only when they do not break a hard rule.
- Keep total cost low enough to leave a budget for activities: read "budget" (group budget and personal caps) and keep each traveler's share of transport plus lodging well under their cap. Do NOT write costs or totals; the code computes them.
- Put a single traveler in a double room only if there is no other option.
- When "feedback" is present, your previous proposal was vetoed. Fix exactly the listed violations and keep everything else that was fine.
- Write notes_he in Hebrew, one or two short sentences explaining the main choices.
- Return JSON only, matching the requested schema.
```

## מה למדתי מהבדיקה הבודדת
הרצתי על s2 עם יעד ETH, בלי פסילות קודמות, ב-`claude-sonnet-5-5`. הסוכן בחר `T-ETH-B1` הלוך ו-`T-ETH-B2` חזור לכל החמישה, `H-ETH-1` (נועה ודנה בזוגי), `H-ETH-2` (איתי ביחיד) ו-`H-ETH-3` (רן ויעל בזוגי). `python -m trip_team check` החזיר `approve` עם 0 הפרות, כלומר גם מדרגות המלון של דנה וגם התקרה של רן נשמרו. בהרצה אחת לא ראיתי כשל.
