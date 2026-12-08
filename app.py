import json, os, urllib.request
from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st

LEVEL = {"کم": 1, "متوسط": 3, "زیاد": 5}

def urgency(days):
    return 5 if days <= 3 else 3 if days <= 7 else 1

def validate(courses, free):
    errors, names = [], [str(c["درس"]).strip() for c in courses]
    if not courses: errors.append("حداقل یک درس وارد کنید.")
    if len(set(names)) != len(names): errors.append("نام درس‌ها تکراری است.")
    for c in courses:
        if any(pd.isna(v) or str(v).strip() == "" for v in c.values()):
            errors.append("همه خانه‌های جدول درس‌ها را کامل کنید.")
        elif c["تاریخ امتحان"] <= date.today():
            errors.append(f"تاریخ امتحان {c['درس']} باید بعد از امروز باشد.")
        elif c["ساعت لازم"] <= 0:
            errors.append(f"ساعت لازم {c['درس']} باید مثبت باشد.")
    if not 0.5 <= free <= 12: errors.append("زمان آزاد روزانه باید بین ۰٫۵ تا ۱۲ ساعت باشد.")
    return errors

def score(c):
    # تسلط کمتر یعنی نیاز بیشتر به تقویت
    need = 6 - LEVEL[c["تسلط"]]
    days = (c["تاریخ امتحان"] - date.today()).days
    return round(0.4 * urgency(days) + 0.3 * LEVEL[c["دشواری"]] + 0.3 * need, 2)

def make_plan(courses, free):
    left = {c["درس"]: int(round(c["ساعت لازم"] * 60)) for c in courses}
    ranked = sorted(courses, key=score, reverse=True)
    rows, day = [], date.today() + timedelta(days=1)
    last = max(c["تاریخ امتحان"] for c in courses)
    while day < last:
        capacity = int(free * 60)
        while capacity > 0:
            ready = [c for c in ranked if left[c["درس"]] > 0 and c["تاریخ امتحان"] > day]
            if not ready: break
            ready.sort(key=lambda c: (c["تاریخ امتحان"], -score(c)))
            pick = ready[0]
            name = pick["درس"]
            minutes = min(60, capacity, left[name])
            rows.append({"تاریخ": day.isoformat(), "درس": name, "دقیقه": minutes})
            left[name] -= minutes
            capacity -= minutes
        day += timedelta(days=1)
    return rows, {n: m for n, m in left.items() if m > 0}

def check_edit(rows, courses, free):
    exams = {c["درس"]: c["تاریخ امتحان"] for c in courses}
    errors, totals = [], {}
    for r in rows:
        try:
            day, mins = date.fromisoformat(r["تاریخ"]), float(r["دقیقه"])
            exam = exams[r["درس"]]
            if not (date.today() < day < exam) or not mins > 0: raise ValueError
        except (KeyError, ValueError, TypeError):
            errors.append(f"ردیف نامعتبر (تاریخ، درس یا دقیقه): {r}")
            continue
        totals[day] = totals.get(day, 0) + mins
    errors += [f"در {d} بیش از زمان آزاد برنامه‌ریزی شده است." for d, m in totals.items() if m > free * 60]
    if not rows: errors.append("برنامه خالی است.")
    return errors

def agent(feedback, courses, free):
    """عامل هوشمند: بازخورد متنی دانشجو را به تغییر ورودی‌ها تبدیل می‌کند."""
    prompt = ("You adjust a study planner. Reply with JSON only: "
              '{"free": number, "hours": {"course": number}, "explanation": "Persian text"}. '
              "You can only change daily free hours and required hours per course. "
              "If the request needs anything else, change nothing and say so.\n"
              f"free={free}\ncourses={json.dumps(courses, ensure_ascii=False, default=str)}\n"
              f"request={feedback}")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps({"model": "claude-haiku-5-5", "max_tokens": 1000,
                         "messages": [{"role": "user", "content": prompt}]}).encode(),
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                 "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as res:
        data = json.load(res)
    text = "".join(b.get("text", "") for b in data["content"])
    return json.loads(text[text.find("{"): text.rfind("}") + 1])

def main():
    st.set_page_config(page_title="برنامه‌ریز درسی HITL")
    st.markdown("<style>.stApp{direction:rtl;text-align:right}</style>", unsafe_allow_html=True)
    st.title("سامانه تصمیم‌یار برنامه درسی")
    s = st.session_state
    if "base" not in s:
        t = date.today()
        s.base = pd.DataFrame(
            [["برنامه‌نویسی", t + timedelta(3), "زیاد", "کم", 4.0],
             ["ریاضی عمومی", t + timedelta(6), "زیاد", "متوسط", 3.0],
             ["مبانی هوش مصنوعی", t + timedelta(8), "متوسط", "زیاد", 2.0]],
            columns=["درس", "تاریخ امتحان", "دشواری", "تسلط", "ساعت لازم"])
    levels = st.column_config.SelectboxColumn(options=list(LEVEL))
    table = st.data_editor(s.base, num_rows="dynamic", column_config={
        "دشواری": levels, "تسلط": levels,
        "تاریخ امتحان": st.column_config.DateColumn()})
    free = st.number_input("ساعت آزاد در هر روز", 0.5, 12.0, 2.0, 0.5)
    courses = table.to_dict("records")
    for c in courses:
        if isinstance(c["تاریخ امتحان"], datetime): c["تاریخ امتحان"] = c["تاریخ امتحان"].date()
    signature = json.dumps([courses, free], default=str, ensure_ascii=False)
    if s.get("signature") != signature:  # با تغییر ورودی، پیشنهاد قبلی باطل می‌شود
        s.signature, s.plan, s.status = signature, None, None

    def propose(cs, hours, note=""):
        s.plan, s.missing = make_plan(cs, hours)
        s.used, s.free, s.note, s.status = cs, hours, note, "پیش‌نویس"
        s.version = s.get("version", 0) + 1

    if st.button("ساخت برنامه پیشنهادی"):
        errors = validate(courses, free)
        for e in errors: st.error(e)
        if not errors: propose(courses, free)
    if s.plan is None: return

    header = st.empty()
    if s.note: st.info(s.note)
    for c in sorted(s.used, key=score, reverse=True):
        st.write(f"{c['درس']}: امتیاز {score(c)} (امتحان {c['تاریخ امتحان']}، دشواری {c['دشواری']}، تسلط {c['تسلط']})")
    for name, mins in s.missing.items():
        st.warning(f"برای {name} {mins} دقیقه جا نشد. زمان آزاد یا ساعت لازم را بازبینی کنید.")
    edited = st.data_editor(pd.DataFrame(s.plan, columns=["تاریخ", "درس", "دقیقه"]),
                            num_rows="dynamic", key=f"plan{s.version}").to_dict("records")
    # ویرایش پس از تأیید، برنامه را دوباره پیش‌نویس می‌کند
    if s.status == "تأییدشده" and edited != s.approved:
        s.status = "پیش‌نویس"
    header.subheader(f"وضعیت: {s.status}")

    ok, no = st.columns(2)
    accept_gap = not s.missing or st.checkbox("می‌دانم برنامه همه ساعت‌های لازم را پوشش نمی‌دهد.")
    if ok.button("تأیید و ذخیره", disabled=not accept_gap):
        errors = check_edit(edited, s.used, s.free)
        for e in errors: st.error(e)
        if not errors:
            record = {"time": datetime.now().isoformat(), "proposed": s.plan,
                      "approved": edited, "uncovered_in_proposal": s.missing}
            with open("approved_plans.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            s.status, s.approved = "تأییدشده", edited
            header.subheader(f"وضعیت: {s.status}")
            st.success("نسخه تأییدشده ذخیره شد.")
    if no.button("رد برنامه"):
        s.plan = None
        st.rerun()

    feedback = st.text_input("درخواست اصلاح از عامل هوشمند (مثلاً: روزی فقط یک ساعت وقت دارم)")
    if st.button("ارسال درخواست", disabled=not feedback):
        if not os.getenv("ANTHROPIC_API_KEY"):
            st.error("کلید ANTHROPIC_API_KEY تنظیم نشده است. جدول را دستی اصلاح کنید.")
            return
        try:
            result = agent(feedback, s.used, s.free)
            new = [{**c, "ساعت لازم": float(result.get("hours", {}).get(c["درس"], c["ساعت لازم"]))} for c in s.used]
            hours = float(result.get("free", s.free))
            errors = validate(new, hours)
            if errors: raise ValueError(" ".join(errors))
        except Exception as e:
            st.error(f"عامل هوشمند پاسخ قابل استفاده نداد: {e}")
        else:
            changes = f" | ساعت روزانه: {hours} | ساعت لازم: " + "، ".join(f"{c['درس']}={c['ساعت لازم']}" for c in new)
            propose(new, hours, result.get("explanation", "") + changes)
            st.rerun()

if __name__ == "__main__":
    main()

