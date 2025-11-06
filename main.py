#!/usr/bin/env python3

import os, csv, json, datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import hashlib, uuid
from getpass import getpass

USERS_FILE = "users.json"
TXN_FILE = "transactions.csv"
GOALS_FILE = "goals.json"
BUDGETS_FILE = "budgets.json"
BACKUP_DIR = "backups"
DATE_FMT = "%Y-%m-%d"


def format_decimal(value):
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")

def get_today_date():
    return dt.date.today().strftime(DATE_FMT)

def get_year_month(date_obj):
    return f"{date_obj.year:04d}-{date_obj.month:02d}"

def hash_text(text):
    return hashlib.sha256(text.encode()).hexdigest()

def parse_date_str(date_str):
    return dt.datetime.strptime(date_str, DATE_FMT).date()


def read_json_file(path, default):
    try:
        if not os.path.exists(path):
            return default
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def write_json_file(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def initialize_files():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    if not os.path.exists(USERS_FILE): write_json_file(USERS_FILE, [])
    if not os.path.exists(GOALS_FILE): write_json_file(GOALS_FILE, {})
    if not os.path.exists(BUDGETS_FILE): write_json_file(BUDGETS_FILE, {})
    if not os.path.exists(TXN_FILE):
        with open(TXN_FILE, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(
                f,
                fieldnames=["transaction_id","user_id","type","amount","category","date","description","payment_method","recurring"]
            ).writeheader()

def backup_all_files():
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for p in [USERS_FILE, TXN_FILE, GOALS_FILE, BUDGETS_FILE]:
        if os.path.exists(p):
            with open(p, "rb") as src, open(os.path.join(BACKUP_DIR, f"{ts}-{os.path.basename(p)}"), "wb") as out:
                out.write(src.read())


def load_transactions():
    rows = []
    with open(TXN_FILE, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            row["amount"] = format_decimal(row["amount"])
            row["recurring"] = row.get("recurring", "").lower()
            rows.append(row)
    return rows

def save_transactions(txns):
    with open(TXN_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["transaction_id","user_id","type","amount","category","date","description","payment_method","recurring"]
        )
        writer.writeheader()
        for t in txns:
            row = dict(t)
            row["amount"] = str(format_decimal(row["amount"]))
            writer.writerow(row)
    backup_all_files()


def register_new_user():
    users = read_json_file(USERS_FILE, [])
    name = input("Name: ").strip()
    if not name:
        print("Name required")
        return None
    currency = (input("Currency (e.g. USD, EGP): ") or "USD").upper()
    while True:
        pin1 = getpass("PIN: "); pin2 = getpass("Confirm: ")
        if pin1 != pin2:
            print("Not same"); continue
        if len(pin1) < 4:
            print("Min 4"); continue
        break
    new_user = {"user_id": str(uuid.uuid4()), "name": name, "password": hash_text(pin1), "currency": currency}
    users.append(new_user)
    write_json_file(USERS_FILE, users)
    backup_all_files()
    print("Registered.")
    return new_user

def login_existing_user():
    users = read_json_file(USERS_FILE, [])
    if not users:
        print("No users. Register first.")
        return register_new_user()
    for i, u in enumerate(users, 1):
        print(f"{i}) {u['name']} ({u['currency']})")
    choice = input("Select #: ").strip()
    if not choice.isdigit() or not (1 <= int(choice) <= len(users)):
        print("Bad choice")
        return None
    user = users[int(choice) - 1]
    for _ in range(3):
        if hash_text(getpass("PIN: ")) == user["password"]:
            print(f"Welcome {user['name']}")
            return user
        print("Wrong PIN")
    return None


def apply_recurring_transactions(user, txns):
    this_month = get_year_month(dt.date.today())
    user_monthly = [t for t in txns if t["user_id"] == user["user_id"] and t["recurring"] == "monthly"]
    ids = {t["transaction_id"] for t in txns}

    def generate_new_txn_id():
        n = 1
        while True:
            s = f"TXN{n:04d}"
            if s not in ids:
                ids.add(s)
                return s
            n += 1

    created = 0
    for t in user_monthly:
        d = parse_date_str(t["date"])
        if get_year_month(d) == this_month:
            continue
        exists = any(
            (x["recurring"] == "monthly" and x["type"] == t["type"] and
             x["category"].lower() == t["category"].lower() and
             format_decimal(x["amount"]) == format_decimal(t["amount"]) and
             get_year_month(parse_date_str(x["date"])) == this_month and
             x["user_id"] == user["user_id"])
            for x in txns
        )
        if exists:
            continue
        nt = dict(t)
        nt["transaction_id"] = generate_new_txn_id()
        nt["date"] = dt.date.today().replace(day=1).strftime(DATE_FMT)
        txns.append(nt)
        created += 1
    if created:
        save_transactions(txns)


def add_transaction(user, txns):
    ttype = input("[income/expense]: ").strip().lower()
    if ttype not in ("income", "expense"):
        print("Type?")
        return
    try:
        amount = format_decimal(input("Amount: ").strip())
        if amount <= 0:
            print("Must > 0")
            return
    except Exception:
        print("Bad amount")
        return
    category = input("Category: ").strip() or ("Salary" if ttype == "income" else "General")
    date = input(f"Date [{get_today_date()}]: ").strip() or get_today_date()
    try:
        parse_date_str(date)
    except:
        print("Bad date")
        return
    desc = input("Description: ").strip()
    pay_method = input("Payment method: ").strip() or "N/A"
    recurring = "monthly" if input("Recurring monthly? [y/N]: ").strip().lower() == "y" else ""
    ids = {x["transaction_id"] for x in txns}
    n = 1
    while True:
        tid = f"TXN{n:04d}"
        if tid not in ids:
            break
        n += 1
    row = {
        "transaction_id": tid,
        "user_id": user["user_id"],
        "type": ttype,
        "amount": amount,
        "category": category,
        "date": date,
        "description": desc,
        "payment_method": pay_method,
        "recurring": recurring
    }
    txns.append(row)
    save_transactions(txns)
    print("Added.")

def list_transactions(user, txns, rows=None):
    rows = rows if rows is not None else [t for t in txns if t["user_id"] == user["user_id"]]
    if not rows:
        print("No data")
        return
    print("\nID     | Date       | Type    | Category        | Amount")
    print("-"*60)
    for t in rows:
        print(f"{t['transaction_id']:<6} | {t['date']} | {t['type']:<7} | {t['category']:<14} | {user['currency']} {format_decimal(t['amount']):>10}")
    print("-"*60, f"\nTotal: {len(rows)}")

def edit_transaction(user, txns):
    tid = input("ID: ").strip().upper()
    for t in txns:
        if t["transaction_id"] == tid and t["user_id"] == user["user_id"]:
            v = input(f"New amount [{t['amount']}]: ").strip()
            if v:
                try: t["amount"] = format_decimal(v)
                except: print("skip amount")
            v = input(f"New category [{t['category']}]: ").strip()
            if v: t["category"] = v
            v = input(f"New date [{t['date']}]: ").strip()
            if v:
                try:
                    parse_date_str(v)
                    t["date"] = v
                except:
                    print("bad date skip")
            v = input(f"Recurring monthly? (y/n, now {t['recurring']}): ").strip().lower()
            if v == "y": t["recurring"] = "monthly"
            elif v == "n": t["recurring"] = ""
            save_transactions(txns)
            print("Updated")
            return
    print("Not found / not yours")

def delete_transaction(user, txns):
    tid = input("ID to delete: ").strip().upper()
    for i, t in enumerate(txns):
        if t["transaction_id"] == tid and t["user_id"] == user["user_id"]:
            if input(f"Delete {tid}? [y/N]: ").strip().lower() == "y":
                txns.pop(i)
                save_transactions(txns)
                print("Deleted")
            else:
                print("Canceled")
            return
    print("Not found / not yours")

def filter_transactions(user, txns):
    me = [t for t in txns if t["user_id"] == user["user_id"]]
    if not me:
        print("No data")
        return []
    f1 = input("From date (YYYY-MM-DD): ").strip()
    f2 = input("To date (YYYY-MM-DD): ").strip()
    cat = input("Category contains: ").strip().lower()
    lo = input("Min amount: ").strip()
    hi = input("Max amount: ").strip()
    sort = (input("Sort by [date/amount/category/type]: ").strip().lower() or "date")
    rev = (input("Desc? [y/N]: ").strip().lower() == "y")

    def ok(t):
        try:
            if f1 and parse_date_str(t["date"]) < parse_date_str(f1): return False
            if f2 and parse_date_str(t["date"]) > parse_date_str(f2): return False
        except: pass
        if cat and cat not in t["category"].lower(): return False
        try:
            if lo and format_decimal(t["amount"]) < format_decimal(lo): return False
            if hi and format_decimal(t["amount"]) > format_decimal(hi): return False
        except: pass
        return True

    res = [t for t in me if ok(t)]
    try:
        key = (lambda x: format_decimal(x["amount"])) if sort == "amount" else (lambda x: x.get(sort, ""))
        res.sort(key=key, reverse=rev)
    except:
        res.sort(key=lambda x: x["date"])
    list_transactions(user, txns, res)
    return res


def calculate_summary(user, txns, month=None):
    me = [t for t in txns if t["user_id"] == user["user_id"]]
    if month:
        me = [t for t in me if get_year_month(parse_date_str(t["date"])) == month]
    inc = sum((format_decimal(t["amount"]) for t in me if t["type"] == "income"), Decimal("0"))
    exp = sum((format_decimal(t["amount"]) for t in me if t["type"] == "expense"), Decimal("0"))
    bal = sum(
        (format_decimal(t["amount"]) if t["type"] == "income" else -format_decimal(t["amount"]) for t in me),
        Decimal("0")
    )
    return {"inc": format_decimal(inc), "exp": format_decimal(exp), "net": format_decimal(inc - exp), "bal": format_decimal(bal)}

def top_expense_categories(user, txns, month=None):
    me = [t for t in txns if t["user_id"] == user["user_id"] and t["type"] == "expense"]
    if month:
        me = [t for t in me if get_year_month(parse_date_str(t["date"])) == month]
    d = {}
    for t in me:
        d[t["category"]] = format_decimal(d.get(t["category"], 0) + format_decimal(t["amount"]))
    return sorted(d.items(), key=lambda kv: kv[1], reverse=True)

def show_dashboard(user, txns):
    mon = get_year_month(dt.date.today())
    sm = calculate_summary(user, txns, mon)
    sa = calculate_summary(user, txns)
    print("\n" + "="*60)
    print("PERSONAL FINANCE MANAGER".center(60))
    print("="*60)
    print(f"User: {user['name']}   Period: {dt.datetime.strptime(mon+'-01','%Y-%m-%d').strftime('%B %Y')}")
    print("-"*60)
    print(f"Total Income : {user['currency']} {sm['inc']}")
    print(f"Total Expense: {user['currency']} {sm['exp']}")
    print(f"Net Savings  : {user['currency']} {sm['net']}")
    print("-"*60)
    print(f"Current Balance (all): {user['currency']} {sa['bal']}")
    cats = top_expense_categories(user, txns, mon)[:3]
    if cats:
        print("\nTop Spending:")
        mx = cats[0][1]
        for n, v in cats:
            bars = "#" * (0 if mx == 0 else int((v/mx)*30))
            print(f"{n:<12} | {bars} {v}")
    else:
        print("\nNo expenses this month.")

def show_monthly_report(user, txns):
    mon = input("Month [YYYY-MM] (blank=current): ").strip() or get_year_month(dt.date.today())
    cats = top_expense_categories(user, txns, mon)
    if not cats:
        print("No expenses.")
        return
    tot = sum(v for _, v in cats)
    print(f"\nCategory breakdown for {mon}:")
    for c, v in cats:
        pct = (float(v/tot)*100) if tot > 0 else 0
        print(f"- {c}: {user['currency']} {v}  ({pct:.1f}%)")


def goals_menu(user):
    goals = read_json_file(GOALS_FILE, {})
    lst = goals.get(user["user_id"], [{"name": "Main Goal", "target": "0", "saved": "0"}])
    print("\n1) Show  2) Set target  3) Add to saved  0) Back")
    ch = input("> ").strip()
    g = lst[0]
    if ch == "1":
        t = format_decimal(g["target"])
        s = format_decimal(g["saved"])
        pct = float((s/t)*100) if t > 0 else 0
        print(f"{g['name']}: {s}/{t} ({pct:.1f}%)")
    elif ch == "2":
        try:
            g["target"] = str(format_decimal(input("Target amount: ").strip()))
        except:
            print("bad")
        goals[user["user_id"]] = [g]
        write_json_file(GOALS_FILE, goals)
        backup_all_files()
        print("Saved")
    elif ch == "3":
        try:
            add = format_decimal(input("Add amount: ").strip())
            g["saved"] = str(format_decimal(format_decimal(g["saved"]) + add))
        except:
            print("bad")
        goals[user["user_id"]] = [g]
        write_json_file(GOALS_FILE, goals)
        backup_all_files()
        print("Updated")

def budgets_menu(user, txns):
    budgets = read_json_file(BUDGETS_FILE, {})
    mon = input("Month [YYYY-MM] (blank=current): ").strip() or get_year_month(dt.date.today())
    cur = budgets.get(user["user_id"], {}).get(mon, {})
    print(f"Current: {cur if cur else '(none)'}")
    while True:
        cat = input("Category (blank=finish): ").strip()
        if not cat:
            break
        try:
            lim = str(format_decimal(input("Limit: ").strip()))
        except:
            print("bad")
            continue
        budgets.setdefault(user["user_id"], {}).setdefault(mon, {})[cat] = lim
    write_json_file(BUDGETS_FILE, budgets)
    backup_all_files()
    print("Saved")


def export_to_csv(user, rows=None):
    txns = load_transactions()
    data = rows if rows is not None else [t for t in txns if t["user_id"] == user["user_id"]]
    with open("export.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["transaction_id","user_id","type","amount","category","date","description","payment_method","recurring"]
        )
        w.writeheader()
        for t in data:
            r = dict(t)
            r["amount"] = str(format_decimal(r["amount"]))
            w.writerow(r)
    print(f"Exported {len(data)} to export.csv")

def import_from_csv(user):
    path = "import.csv"
    if not os.path.exists(path):
        print("Put import.csv first")
        return
    txns = load_transactions()
    ids = {t["transaction_id"] for t in txns}
    add = 0
    with open(path, "r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        n = 1
        for a in r:
            try:
                parse_date_str(a["date"])
                amt = format_decimal(a["amount"])
            except:
                continue
            tid = a.get("transaction_id") or f"TXN{n:04d}"
            while tid in ids:
                tid = f"TXN{n:04d}"
                n += 1
            ids.add(tid)
            txns.append({
                "transaction_id": tid,
                "user_id": user["user_id"],
                "type": a.get("type", "expense"),
                "amount": amt,
                "category": a.get("category", "General"),
                "date": a["date"],
                "description": a.get("description", ""),
                "payment_method": a.get("payment_method", "N/A"),
                "recurring": a.get("recurring", "").lower()
            })
            add += 1
    save_transactions(txns)
    print(f"Imported {add}")


def transactions_menu(user, txns):
    while True:
        print("\n[Transactions] 1)Add 2)List 3)Edit 4)Delete 5)Filter 6)Export 7)Import 0)Back")
        c = input("> ").strip()
        if c == "1": add_transaction(user, txns)
        elif c == "2": list_transactions(user, txns)
        elif c == "3": edit_transaction(user, txns)
        elif c == "4": delete_transaction(user, txns)
        elif c == "5": filter_transactions(user, txns)
        elif c == "6": export_to_csv(user)
        elif c == "7": import_from_csv(user)
        elif c == "0": return
        else: print("??")

def reports_menu(user, txns):
    while True:
        print("\n[Reports] 1)Dashboard 2)Monthly 0)Back")
        c = input("> ").strip()
        if c == "1": show_dashboard(user, txns)
        elif c == "2": show_monthly_report(user, txns)
        elif c == "0": return
        else: print("??")

def advanced_menu(user, txns):
    while True:
        print("\n[Advanced] 1)Goals 2)Budgets 0)Back")
        c = input("> ").strip()
        if c == "1": goals_menu(user)
        elif c == "2": budgets_menu(user, txns)
        elif c == "0": return
        else: print("??")

def main_menu(user):
    txns = load_transactions()
    apply_recurring_transactions(user, txns)
    while True:
        print("\n[Main] 1)Transactions 2)Reports 3)Goals/Budgets 4)Switch 0)Exit")
        c = input("> ").strip()
        if c == "1":
            transactions_menu(user, txns)
            txns = load_transactions()
        elif c == "2":
            reports_menu(user, txns)
        elif c == "3":
            advanced_menu(user, txns)
        elif c == "4":
            return
        elif c == "0":
            print("Bye")
            return
        else:
            print("??")


def main():
    initialize_files()
    backup_all_files()
    print("Personal Finance (simple)")
    while True:
        print("\n[L]ogin  [R]egister  [Q]uit")
        a = input("> ").strip().lower()
        if a == "q":
            break
        elif a == "r":
            u = register_new_user()
            if u: main_menu(u)
        elif a == "l":
            u = login_existing_user()
            if u: main_menu(u)
        else:
            print("??")

if __name__ == "__main__":
    main()
