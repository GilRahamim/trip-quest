# שלב 1: הסוכן היחיד

## באיזה כלי ומודל בניתם
סוכן יחיד בקוד (Python, LangChain `init_chat_model`, קריאה אחת ללא כלים, `python -m trip_team stage1 <תרחישים>`). הרצנו אותו עם שני מודלים של Anthropic, לפי ערך `TRIP_LLM`:
- `anthropic:claude-sonnet-5-5` (ברירת המחדל, `runs/run1` עד `runs/run4`).
- `anthropic:claude-haiku-5-5` (`runs/run5` ו-`runs/run6`).

שני המודלים לא מקבלים פרמטר `temperature`, לכן התוצאות משתנות מהרצה להרצה.

## הפרומפט המלא של הסוכן
```text
You are a travel planner. Plan the trip described in the scenario for the whole group.

Use only IDs (transport, hotels, activities) that appear in the data files you are given. Respect every traveler's constraints. Return the result as a trip_plan JSON object in exactly the same format as the example trip plan, and nothing else.
```
הודעת המשתמש מכילה את קובץ התרחיש, את כל קובצי הנתונים (rules, transport, hotels, activities), את `example_trip_plan.json` ואת ה-README של הפורמט.

## על אילו תרחישים הרצתם
- "סוף שבוע עמוס" (s2) ו"האותיות הקטנות" (s3): שני המודלים עברו אותם עם 0 הפרות בכל ההרצות (run1, run2, run5, run6).
- הוספנו גם את s1 ואת s4, כי ב-s2 וב-s3 לא נמצאו כשלים קשיחים ורצינו לחפש אותם. s1 עבר גם הוא עם 0 הפרות. ב-s4 שני המודלים החזירו `infeasible` נכון, ונכשלו רק בפורמט השדה `relaxes`.
