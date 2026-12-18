# דיאגרמת הצוות

הסוכנים לא מדברים זה עם זה: הכול עובר דרך סוכן הנסיעות. מנוע החוקים הוא קוד (כלי), והקו אליו מקווקו.

```mermaid
flowchart TD
    TA["סוכן הנסיעות"]
    LG["logistics"]
    IT["itinerary"]
    RE[("מנוע החוקים (קוד, לא סוכן)")]

    TA -->|"הצעה: משימה, יעד, תקציב"| LG
    LG -->|"הצעה: תחבורה ולינה"| TA
    TA -->|"פסילה / תיקון"| LG
    TA -->|"הצעה: משבצות ותקציב פעילויות"| IT
    IT -->|"הצעה: ימים ופעילויות"| TA
    TA -->|"פסילה / תיקון"| IT
    TA -->|"אישור: תוכנית סופית"| OUT["trip_plan"]
    TA -.->|"בדיקה: approve או veto"| RE
```

**ניתוב פסילות.** כל הפרה מגיעה ממנוע החוקים עם בעלים שמתקן אותה. ב-`budget` וב-`personal_budget` ה-LLM של סוכן הנסיעות בוחר (הקוד כופה logistics אם אין פעילויות בתשלום). סבב 3 שנכשל מוביל ל-`escalate`.

```mermaid
flowchart LR
    V["הפרה שמנוע החוקים דיווח"]
    V -->|"transport, lodging, steps במלון"| LG["logistics"]
    V -->|"activity, grounding בפעילות, dietary, timing, overlap, steps בפעילות"| IT["itinerary"]
    V -->|"budget, personal_budget"| EI["סוכן הנסיעות בוחר: logistics או itinerary"]
    V -->|"passport, abroad_only, documents, destination, everyone_travels"| TA["סוכן הנסיעות: escalate"]
    LG -->|"תיקון, סבב + 1"| R3{"סבב 3 נכשל?"}
    IT -->|"תיקון, סבב + 1"| R3
    EI -->|"תיקון, סבב + 1"| R3
    R3 -->|"כן"| ESC["escalate: חלופות ושאלה לנועה"]
    R3 -->|"לא"| OK["בדיקה חוזרת במנוע החוקים"]
```
