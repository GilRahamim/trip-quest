# סוכן הנסיעות (Orchestrator)

## תפקיד
סוכן הנסיעות (`travel_agent`) הוא גרף LangGraph (`make_graph` ב-`trip_team/agents/travel_agent.py`) שמנהל את הצוות: הוא קובע את הסדר, מעביר כל הצעה למנוע החוקים (קוד, לא סוכן), מחזיר הצעה שנפסלה לסוכן שאחראי לתקן אותה, סופר סבבים, עוצר, פונה לנועה כשאין פתרון, מרכיב את `trip_plan` וכותב את ה-trace.

ה-LLM של סוכן הנסיעות עושה רק ארבעה דברים: בוחר יעד מבין היעדים שהמנוע אישר, כותב את הסבר הפסילה (VetoNote), כותב את ה-`tradeoffs` וכותב את `question_for_human`. הוא לא מחליט אם הצעה עוברת, לא מחשב תקציב ולא קובע מסמכים: את כל אלה עושה קוד.

## הוראות (הפרומפט המלא)
זה הפרומפט המלא מ-`trip_team/prompts/travel_agent.md`. ה-LLM מקבל אותו בכל אחת משלוש המשימות (`choose_destination`, `tradeoffs`, `question_for_human`), והודעת המשתמש מתחילה ב-`## task` שאומר איזו משימה לבצע.

```text
You are the travel agent of a trip-planning team: the orchestrator. Two specialist agents work for you (logistics: transport and lodging; itinerary: daily activities). A deterministic rules engine (code, not an agent) checks every proposal and decides approve or veto. You never decide a verdict, never compute costs, budgets or documents, and never invent an ID.

The user message starts with a "## task" section. Do only that task.

Task "choose_destination":
- The "screens" section lists ONLY the destinations the rules engine allowed, each with its minimum possible total cost (min_total) and per-traveler minimum (min_by_traveler).
- Pick exactly one of them. Prefer the cheapest one that leaves the most room in the budget for activities, unless the travelers' wishes clearly favor another allowed destination.
- Write reason_he in Hebrew: one short sentence naming the destination ID and the concrete reason (amounts, travelers).

Task "tradeoffs":
- The "soft_wishes" section lists wishes the plan does not fully meet (warnings from code). The "decisions" section lists the room and hotel choices that were made.
- Return one tradeoff per real compromise: traveler_id (only an id from "travelers"), issue, decision, reason. Write issue, decision and reason in Hebrew, short and concrete (IDs, names, amounts from the input only).
- Do not promise anything the plan does not contain. If there is nothing to explain, return an empty list.

Task "question_for_human":
- No plan meets every hard constraint. The "violated_constraints" section says why. The "alternatives" section lists the full alternative plans the team built, numbered, each with the constraint it relaxes, its destination, who travels and its total cost.
- Write question_he in Hebrew: ONE question addressed to Noa (the organizer) that asks her which alternative to choose. Name every alternative by its number, the constraint it relaxes, its destination and its total, using only facts from the input. One sentence of context at most, then the question. Do not recommend relaxing anything that is not in the list, and do not invent options.

Return JSON only, matching the requested schema.
```

להסבר הפסילה יש פרומפט נפרד, `trip_team/prompts/veto_note.md`. הוא נקרא רק אחרי שמנוע החוקים כבר פסל, ואומר ל-LLM שהפסיקה סופית ושתפקידו לכתוב הערה קצרה (`route_to`, `summary_he`, `fixes`) עם מזהים מהקלט בלבד.

## סדר עבודה ותלויות
1. **סינון (`screen`)**: מנוע החוקים בודק כל יעד לפני שמישהו מציע משהו: דרכון (יעל ואתונה), דרישת חו"ל, והעלות המינימלית האפשרית של היעד (בלי פעילויות) מול התקציב הקבוצתי ומול התקרה האישית של רן. כך התקציב נבדק לפני כל הזמנה.
2. **בחירת יעד (`choose_destination`)**: ה-LLM בוחר רק מבין היעדים שעברו. הסכמה מקבלת רק את המזהים האלה. אם הבחירה לא תקינה, הקוד לוקח את היעד המותר הזול ביותר.
3. **לוגיסטיקה (`logistics`)**: הסוכן `logistics` מציע תחבורה ולינה.
4. **בדיקה (`review_logistics`)**: מנוע החוקים בודק את ההצעה. אם היא עוברת, הקוד מחשב **מעטפת** (`envelope`): כמה כסף נשאר לפעילויות לקבוצה ולכל מטייל עם תקרה. ב-s2, למשל: "מעטפת לפעילויות: 7900 לקבוצה; רן: 1560".
5. **פעילויות (`itinerary`)**: הסוכן `itinerary` מקבל את הלוגיסטיקה המאושרת ואת המעטפת, ובונה את הימים. הוא לא יכול לחרוג מכסף שכבר הוקצה לטיסות ולמלון.
6. **בדיקה מלאה (`review_plan`)**: הקוד מרכיב את התוכנית (תקציב ממודול `costs`, מסמכים מ-`rules.json`) ומנוע החוקים בודק את כולה.
7. **הרכבה (`assemble`)**: ה-LLM כותב `tradeoffs` למשאלות שלא התקיימו במלואן, וסוכן הנסיעות כותב `approve` סופי.

התלויות: אין לוגיסטיקה בלי יעד מאושר, ואין פעילויות בלי לוגיסטיקה מאושרת ומעטפת. אם הסינון לא משאיר אף יעד, הגרף עוצר מיד ולא מפעיל אף סוכן (כך ב-s4).

## איך הוא מנהל פסילות
- **מי מחליט:** מנוע החוקים בלבד. כל `Violation` מסומנת בבעלים שאמור לתקן: `logistics` (תחבורה, לינה, מדרגות במלון), `itinerary` (פעילויות, שעות, תזונה, חפיפות), `either` (תקציב) או `travel_agent` (דרכון, חו"ל, מסמכים).
- **מה ה-LLM מוסיף:** אחרי הפסילה, ה-LLM של סוכן הנסיעות כותב VetoNote: הסבר בעברית, הצעות תיקון קונקרטיות (`replace_id` → `with_id`), ובחירת מי מתקן כשהבעלים הוא `either`. הוא לא יכול להפוך פסילה לאישור.
- **שמירה בקוד (`guard_veto_note`):** אם ה-LLM מנתב למי שלא אחראי, הקוד מנתב לבעלים הנכון. ב-`either` בלי פעילויות בתשלום, הקוד מנתב ל-`logistics` (קיצוץ פעילויות לא יעזור). הצעת תיקון עם מזהה שלא שייך לעיר היעד נמחקת.
- **גיבוי דטרמיניסטי:** אם ה-LLM נכשל או מחזיר הערה ריקה, הקוד כותב הערה בעצמו: ההודעות של המנוע, הבעלים של ההפרה הראשונה, בלי הצעות. כשההפרה שייכת ל-`travel_agent` (למשל דרכון), אין קריאה ל-LLM בכלל.
- **החזרה לתיקון:** `send_back` מעלה את הסבב באחד, כותב ב-trace `revise` ("סבב 2: מחזיר ל-itinerary לתיקון: ..."), ושולח לסוכן הבעלים את ההפרות שלו, את ההצעה הקודמת ואת ה-VetoNote. הסוכן מחזיר הצעה מתוקנת (`revise`) ומנוע החוקים בודק שוב.
- **עד 3 סבבים:** פסילה שעדיין עומדת בסבב 3, או הפרה שרק סוכן הנסיעות יכול לטפל בה, עוצרת את הבנייה ועוברת ל-`escalate` (פירוט ב-`rules.md`).
- **הצעה לא תקינה:** אם סוכן מחזיר פלט שלא עומד בסכמה גם אחרי ניסיון חוזר, זו פסילה מסוג `grounding` באותו סבב.

## איך הסוכנים מדברים
- `logistics` ו-`itinerary` לא מכירים זה את זה ולא קוראים זה לזה. כל אחד הוא פונקציה שהגרף קורא לה, וכל קלט שלו נבנה על ידי סוכן הנסיעות.
- ההודעות הן סכמות מוגדרות (Pydantic): `LogisticsProposal`, `ItineraryProposal`, `DestinationChoice`, `VetoNote`, `Tradeoff`, `HumanQuestion`. שדות המזהים בהצעות של המומחים הם `Literal` של המזהים של עיר היעד בלבד, כך שמזהה ממוצא לא עובר את הסכמה.
- כל הודעה נכתבת ל-trace ברגע שהיא קורית, על ידי הצומת שפועל: הצעה (`propose`), פסילה (`veto`), החזרה ותיקון (`revise`), אישור (`approve`) ופנייה לנועה (`escalate`). מנוע החוקים לא מופיע ב-trace כסוכן: ההחלטות שלו נרשמות כ-`approve` או `veto` של סוכן הנסיעות. (בטקסט של אירועי ה-trace שהקוד כותב הוא נקרא "מנוע הכללים": זה אותו מנוע.)
- הקבצים ב-`your_solution/outputs/` נכתבו מהרצה אחת של `python -m trip_team run --all` עם `claude-sonnet-5-5`, ולא נערכו ידנית.
