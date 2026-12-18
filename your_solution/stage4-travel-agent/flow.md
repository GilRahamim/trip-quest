# תרשים זרימה

התרשים משקף את הגרף האמיתי: הצמתים והקשתות של `make_graph` ב-`trip_team/agents/travel_agent.py` (בתוך המסגרת), ומה ש-`run_scenario` עושה כשהבנייה לא מסתיימת (מחוץ למסגרת). הנתבים: `after_screen`, `after_choose`, `after_review`, `after_send_back`. מנוע החוקים הוא קוד שסוכן הנסיעות קורא לו בצמתים `screen`, `review_logistics` ו-`review_plan`.

```mermaid
flowchart TD
    IN["תרחיש s1..s4"] --> SCREEN

    subgraph G["make_graph: בנייה אחת, סבב 1 עד 3"]
        SCREEN["screen<br/>מנוע החוקים מסנן יעדים"]
        CHOOSE["choose_destination<br/>LLM בוחר רק מבין המותרים"]
        LOG["logistics<br/>סוכן: תחבורה ולינה"]
        RL{"review_logistics<br/>מנוע החוקים"}
        ITIN["itinerary<br/>סוכן: פעילויות בתוך המעטפת"]
        RP{"review_plan<br/>מנוע החוקים, תוכנית מלאה"}
        SB["send_back<br/>VetoNote, סבב +1, revise"]
        ASM["assemble<br/>tradeoffs + approve"]
        STOP["stop<br/>הבנייה נכשלה"]

        SCREEN -->|"יש יעד מותר"| CHOOSE
        SCREEN -->|"אין יעד מותר"| STOP
        CHOOSE --> LOG
        LOG --> RL
        RL -->|"approve + envelope"| ITIN
        RL -->|"veto, סבב קטן מ-3"| SB
        ITIN --> RP
        RP -->|"approve"| ASM
        RP -->|"veto, סבב קטן מ-3"| SB
        SB -->|"route_to = logistics"| LOG
        SB -->|"route_to = itinerary"| ITIN
        RL -->|"veto בסבב 3, או הפרה של travel_agent"| STOP
        RP -->|"veto בסבב 3, או הפרה של travel_agent"| STOP
    end

    ASM --> FEAS["trip_plan feasible + trace"]
    STOP --> ESC["escalate<br/>violated_constraints"]
    ESC --> ALT["לכל מפתח relax לפי הסדר:<br/>budget, passport, abroad_only, everyone_travels<br/>בנייה מלאה מחדש באותו גרף, מסבב 1"]
    ALT --> RECHECK{"הבנייה הסתיימה והחלופה עוברת את התרחיש המלא<br/>תחת ה-relaxes שלה?"}
    RECHECK -->|"כן"| KEEP["נשמרת כחלופה"]
    RECHECK -->|"לא"| DROP["נזרקת"]
    KEEP --> ENOUGH{"לפחות 2 חלופות?"}
    DROP --> ENOUGH
    ENOUGH -->|"כן"| Q["question_for_human<br/>LLM כותב שאלה אחת לנועה"]
    Q --> INF["escalate: שאלה לנועה<br/>trip_plan infeasible + trace"]
    ENOUGH -->|"לא"| ERR["EscalationError<br/>לא נכתב אף קובץ לתרחיש"]
```

הערות:
- הקשת `choose_destination` → `stop` קיימת בקוד (`after_choose`), אבל בפועל הצומת תמיד בוחר יעד מותר, ולכן היא לא מצוירת.
- חלופות נבנות קודם ממפתח אחד. רק אם יש פחות מ-2, הקוד מנסה צירופים של מפתחות. מפתח שלא משחרר שום דבר שחוסם באמת לא נבנה בכלל.
- עוצרים אחרי 3 חלופות (`MAX_ALTERNATIVES`). בנייה של חלופה שנעצרת באמצע לא כותבת `escalate` נוסף, היא פשוט נזרקת.
- ב-s4 הסינון לא השאיר אף יעד, ולכן הבנייה הראשית עצרה ב-`screen` בלי להפעיל אף סוכן, ונבנו 3 חלופות: `budget` (LON), `passport` (ATH), `abroad_only` (ETH).
