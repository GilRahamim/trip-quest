# Trip Quest: צוות סוכנים לתכנון טיול קבוצתי

צוות של 3 סוכנים (סוכן נסיעות שמנהל, `logistics`, `itinerary`) ומנוע חוקים בקוד שמחליט על כל אישור ופסילה. הצוות מתכנן טיול ל-5 מטיילים בתרחישים s1 עד s4, ופונה לנועה עם חלופות כשאין פתרון.
נבנה ב-Python עם LangGraph. המודל: `anthropic:claude-sonnet-5-5` כברירת מחדל, ואפשר להחליף דרך `TRIP_LLM`.
הרצה: `cd your_solution/yourProjectCode`, התקנה לפי ה-[README שם](your_solution/yourProjectCode/README.md), ואז `python -m trip_team run --all`.
התוצרים (`trip_plan_s1..s4.json` ו-`trace_s1..s4.json`) נמצאים ב-[`your_solution/outputs/`](your_solution/outputs/), ותיעוד השלבים ב-`your_solution/stage1` עד `stage4`.
