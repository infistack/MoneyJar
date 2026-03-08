#!/usr/bin/env python3
"""
MoneyJar - Self-hosted personal finance tracker
Run: pip install flask && python app.py
Visit: http://localhost:5050
Data stored in moneyjar.db (SQLite) in the same directory
"""

import calendar
import io
import json
import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import Flask, Response, jsonify, request, send_file

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'moneyjar.db')

# ─────────────────────────────────────────────
# Database helpers
# ─────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn

def add_months(d, months):
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return d.replace(year=year, month=month, day=day)

def advance_date(d, freq):
    if freq == 'weekly':    return d + timedelta(days=7)
    if freq == 'fortnightly': return d + timedelta(days=14)
    if freq == 'monthly':   return add_months(d, 1)
    if freq == 'quarterly': return add_months(d, 3)
    if freq == 'yearly':    return add_months(d, 12)
    return d

def monthly_equivalent(amount, freq):
    """Convert any frequency to monthly equivalent amount"""
    if freq == 'weekly':      return amount * 52 / 12
    if freq == 'fortnightly': return amount * 26 / 12
    if freq == 'monthly':     return amount
    if freq == 'quarterly':   return amount / 3
    if freq == 'yearly':      return amount / 12
    return amount

def rows_to_list(rows):
    return [dict(r) for r in rows]

# ─────────────────────────────────────────────
# DB init + sample data
# ─────────────────────────────────────────────

def init_db():
    with get_db() as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'everyday',
                balance REAL NOT NULL DEFAULT 0,
                include_in_liquid INTEGER NOT NULL DEFAULT 1,
                include_in_net_worth INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'expense',
                color TEXT DEFAULT '#888888',
                icon TEXT DEFAULT '💰'
            );
            CREATE TABLE IF NOT EXISTS scheduled_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                category_id INTEGER,
                frequency TEXT NOT NULL DEFAULT 'monthly',
                next_date TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (category_id) REFERENCES categories(id)
            );
            CREATE TABLE IF NOT EXISTS actual_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                category_id INTEGER,
                date TEXT NOT NULL,
                notes TEXT,
                FOREIGN KEY (category_id) REFERENCES categories(id)
            );
            CREATE TABLE IF NOT EXISTS investments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                ticker TEXT,
                units REAL NOT NULL DEFAULT 0,
                avg_buy_price REAL NOT NULL DEFAULT 0,
                current_price REAL NOT NULL DEFAULT 0,
                exchange TEXT DEFAULT 'ASX',
                div_yield REAL DEFAULT 0,
                color TEXT DEFAULT '#888888'
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL,
                color TEXT DEFAULT '#888888'
            );
            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                last4 TEXT,
                credit_limit REAL DEFAULT 0,
                due_day INTEGER DEFAULT 25,
                statement_start INTEGER DEFAULT 1,
                statement_end INTEGER DEFAULT 28
            );
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                target_amount REAL NOT NULL,
                current_amount REAL NOT NULL DEFAULT 0,
                color TEXT DEFAULT '#2d6a4f',
                icon TEXT DEFAULT '🎯'
            );
            CREATE TABLE IF NOT EXISTS scenarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                color TEXT DEFAULT '#e74c3c',
                changes TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
        ''')
        count = conn.execute('SELECT COUNT(*) FROM accounts').fetchone()[0]
        if count == 0:
            _insert_sample_data(conn)

def _insert_sample_data(conn):
    today = date.today()

    accs = [
        ('Everyday Account',    'everyday',       4850,   1, 1),
        ('High Interest Savings','savings',        18200,  1, 1),
        ('Mortgage Offset',     'mortgage_offset',42500,  1, 1),
        ('Investments',         'investment',     30303,  1, 1),
        ('Property',            'property',       580000, 0, 1),
        ('Superannuation',      'super',          145000, 0, 1),
        ('Other Assets',        'other',          15000,  0, 1),
    ]
    conn.executemany('INSERT INTO accounts (name,type,balance,include_in_liquid,include_in_net_worth) VALUES (?,?,?,?,?)', accs)

    cats = [
        ('Income',       'income',  '#2d6a4f', '💰'),
        ('Housing',      'expense', '#c97d2e', '🏠'),
        ('Utilities',    'expense', '#5e8fa3', '⚡'),
        ('Food & Dining','expense', '#e07b54', '🍽️'),
        ('Transport',    'expense', '#6b8e5e', '🚗'),
        ('Health',       'expense', '#9b59b6', '❤️'),
        ('Entertainment','expense', '#e74c3c', '🎬'),
        ('Personal',     'expense', '#f39c12', '👤'),
    ]
    conn.executemany('INSERT INTO categories (name,type,color,icon) VALUES (?,?,?,?)', cats)

    # next_date helpers
    def nd(day, months_ahead=0):
        d = add_months(today, months_ahead)
        last_day = calendar.monthrange(d.year, d.month)[1]
        return d.replace(day=min(day, last_day)).isoformat()

    scheds = [
        ('Salary',          7378,  1, 'fortnightly', nd(13)),
        ('Partner Salary',  6727,  1, 'fortnightly', nd(20)),
        ('Mortgage',        -2850, 2, 'monthly',     nd(1, 1)),
        ('Council Rates',   -480,  2, 'quarterly',   nd(1, 1)),
        ('Electricity',     -163,  3, 'monthly',     nd(1, 1)),
        ('Gas',             -89,   3, 'monthly',     nd(1, 1)),
        ('Internet',        -90,   3, 'monthly',     nd(1, 1)),
        ('Mobile',          -80,   3, 'monthly',     nd(1, 1)),
        ('Groceries',       -280,  4, 'monthly',     nd(14, 1)),
        ('Coffee & Snacks', -35,   4, 'monthly',     nd(12, 1)),
        ('Eating Out',      -95,   4, 'monthly',     nd(14, 1)),
        ('Petrol',          -70,   5, 'monthly',     nd(12, 1)),
        ('Health Insurance',-285,  6, 'monthly',     nd(15, 1)),
        ('Gym',             -60,   6, 'monthly',     nd(1, 1)),
        ('Streaming',       -35,   7, 'monthly',     nd(5, 1)),
        ('Haircut',         -60,   8, 'monthly',     nd(10, 1)),
    ]
    conn.executemany('INSERT INTO scheduled_transactions (description,amount,category_id,frequency,next_date) VALUES (?,?,?,?,?)', scheds)

    evts = [
        (add_months(today, 1).replace(day=1).isoformat(), 'New Sofa',       -1800, '#e07b54'),
        (add_months(today, 2).replace(day=1).isoformat(), 'Weekend Getaway',-900,  '#e07b54'),
        (add_months(today, 3).replace(day=1).isoformat(), 'Bonus',           2500, '#2d6a4f'),
        (add_months(today, 5).replace(day=1).isoformat(), 'Tax Return',      3400, '#2d6a4f'),
    ]
    conn.executemany('INSERT INTO events (date,description,amount,color) VALUES (?,?,?,?)', evts)

    invs = [
        ('Vanguard Australian Shares','VAS', 150,  89.50,  97.20,  'ASX', 3.80, '#e07b54'),
        ('Vanguard Intl Shares',      'VGS', 80,  105.00, 118.40, 'ASX', 1.60, '#5e8fa3'),
        ('Commonwealth Bank',         'CBA', 20,  115.00, 178.15, 'ASX', 3.20, '#2d6a4f'),
        ('Nasdaq 100 ETF',            'NDQ', 25,   90.00, 107.52, 'ASX', 0.50, '#9b59b6'),
    ]
    conn.executemany('INSERT INTO investments (name,ticker,units,avg_buy_price,current_price,exchange,div_yield,color) VALUES (?,?,?,?,?,?,?,?)', invs)

    cards = [
        ('Qantas Points Visa', '4821', 12000, 15, 28, 27),
        ('Everyday Mastercard','7103',  6000, 25,  8,  7),
    ]
    conn.executemany('INSERT INTO cards (name,last4,credit_limit,due_day,statement_start,statement_end) VALUES (?,?,?,?,?,?)', cards)

    goals = [
        ('Emergency Fund', 20000, 20000, '#2d6a4f', '🛡️'),
        ('Japan Trip',      5000,  4200, '#c97d2e', '✈️'),
        ('New Car Fund',   15000, 15000, '#5e8fa3', '🚗'),
    ]
    conn.executemany('INSERT INTO goals (name,target_amount,current_amount,color,icon) VALUES (?,?,?,?,?)', goals)

    conn.execute("INSERT INTO scenarios (name,description,color,changes) VALUES ('Job Loss','What if primary income stops?','#e74c3c','[{\"type\":\"remove_income\",\"description\":\"Salary\",\"amount\":7378}]')")

    conn.execute("INSERT INTO settings (key,value) VALUES ('currency','AUD')")
    conn.execute("INSERT INTO settings (key,value) VALUES ('currency_symbol','$')")

# ─────────────────────────────────────────────
# Projection calculation helpers
# ─────────────────────────────────────────────

def get_scheduled_transactions():
    with get_db() as conn:
        rows = conn.execute('''
            SELECT s.*, c.name as category_name, c.type as category_type, c.color as category_color
            FROM scheduled_transactions s
            LEFT JOIN categories c ON s.category_id = c.id
            WHERE s.is_active = 1
        ''').fetchall()
        return rows_to_list(rows)

def get_events():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM events ORDER BY date').fetchall()
        return rows_to_list(rows)

def calculate_monthly_net(scheduled, month_date, events=None):
    """Calculate net cashflow for a specific month"""
    income = 0
    expenses = 0
    for t in scheduled:
        me = monthly_equivalent(t['amount'], t['frequency'])
        if me > 0:
            income += me
        else:
            expenses += abs(me)

    # Add events in this month
    if events:
        m_start = month_date.replace(day=1)
        m_end = month_date.replace(day=calendar.monthrange(month_date.year, month_date.month)[1])
        for e in events:
            ed = datetime.strptime(e['date'], '%Y-%m-%d').date()
            if m_start <= ed <= m_end:
                if e['amount'] > 0:
                    income += e['amount']
                else:
                    expenses += abs(e['amount'])
    return income, expenses

def calculate_projections(months=24, scenario_changes=None):
    with get_db() as conn:
        liquid_balance = conn.execute(
            'SELECT SUM(balance) FROM accounts WHERE include_in_liquid=1'
        ).fetchone()[0] or 0

    scheduled = get_scheduled_transactions()
    events = get_events()
    today = date.today()

    if scenario_changes:
        for change in scenario_changes:
            if change.get('type') == 'remove_income':
                scheduled = [s for s in scheduled if s['description'] != change.get('description')]
            elif change.get('type') == 'add_expense':
                scheduled.append({
                    'amount': -abs(change.get('amount', 0)),
                    'frequency': change.get('frequency', 'monthly'),
                    'category_type': 'expense'
                })

    rows = []
    balance = liquid_balance
    for i in range(months + 1):
        month_date = add_months(today, i)
        if i == 0:
            rows.append({'month': month_date.strftime('%b %Y'), 'date': month_date.isoformat(),
                         'opening': round(balance, 2), 'income': 0, 'expenses': 0,
                         'net': 0, 'closing': round(balance, 2)})
            continue
        inc, exp = calculate_monthly_net(scheduled, month_date, events)
        net = inc - exp
        closing = balance + net
        rows.append({
            'month':   month_date.strftime('%b %Y'),
            'date':    month_date.isoformat(),
            'opening': round(balance, 2),
            'income':  round(inc, 2),
            'expenses':round(exp, 2),
            'net':     round(net, 2),
            'closing': round(closing, 2),
        })
        balance = closing
    return rows

def get_upcoming(days=14):
    scheduled = get_scheduled_transactions()
    today = date.today()
    end = today + timedelta(days=days)
    items = []
    for t in scheduled:
        try:
            current = datetime.strptime(t['next_date'], '%Y-%m-%d').date()
        except Exception:
            continue
        # walk forward until past today
        while current < today:
            current = advance_date(current, t['frequency'])
        # collect occurrences in window
        while current <= end:
            items.append({**t, 'occurrence_date': current.isoformat()})
            current = advance_date(current, t['frequency'])
    items.sort(key=lambda x: x['occurrence_date'])
    return items

# ─────────────────────────────────────────────
# Routes – static
# ─────────────────────────────────────────────

@app.route('/')
def index():
    with open(os.path.join(BASE_DIR, 'templates', 'index.html'), 'r', encoding='utf-8') as f:
        return Response(f.read(), mimetype='text/html')

# ─────────────────────────────────────────────
# Routes – dashboard
# ─────────────────────────────────────────────

@app.route('/api/dashboard')
def dashboard():
    with get_db() as conn:
        liquid = conn.execute('SELECT SUM(balance) FROM accounts WHERE include_in_liquid=1').fetchone()[0] or 0
        net_worth = conn.execute('SELECT SUM(balance) FROM accounts WHERE include_in_net_worth=1').fetchone()[0] or 0

    scheduled = get_scheduled_transactions()
    total_income = sum(monthly_equivalent(t['amount'], t['frequency']) for t in scheduled if t['amount'] > 0)
    total_expenses = abs(sum(monthly_equivalent(t['amount'], t['frequency']) for t in scheduled if t['amount'] < 0))
    monthly_net = total_income - total_expenses

    savings_rate = round((monthly_net / total_income * 100) if total_income > 0 else 0, 1)
    runway = round(liquid / total_expenses) if total_expenses > monthly_net and total_expenses > 0 else None

    projections = calculate_projections(24)
    chart_data = [{'date': r['date'], 'month': r['month'], 'balance': r['closing']} for r in projections]

    forecast_3m = projections[3]['closing'] if len(projections) > 3 else liquid
    forecast_delta = round(forecast_3m - liquid, 2)

    upcoming = get_upcoming(14)

    today = date.today()
    m_income, m_exp = calculate_monthly_net(scheduled, today)
    events = get_events()
    today_month_events = [e for e in events if e['date'][:7] == today.isoformat()[:7]]
    for e in today_month_events:
        if e['amount'] > 0: m_income += e['amount']
        else: m_exp += abs(e['amount'])

    return jsonify({
        'liquid_balance':   round(liquid, 2),
        'net_worth':        round(net_worth, 2),
        'savings_rate':     savings_rate,
        'monthly_income':   round(total_income, 2),
        'monthly_expenses': round(total_expenses, 2),
        'monthly_net':      round(monthly_net, 2),
        'runway':           runway,
        'forecast_3m':      round(forecast_3m, 2),
        'forecast_delta':   forecast_delta,
        'chart_data':       chart_data,
        'upcoming':         upcoming[:20],
        'monthly_summary':  {
            'income':   round(m_income, 2),
            'expenses': round(m_exp, 2),
            'net':      round(m_income - m_exp, 2),
        }
    })

# ─────────────────────────────────────────────
# Routes – accounts
# ─────────────────────────────────────────────

@app.route('/api/accounts', methods=['GET'])
def get_accounts():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM accounts ORDER BY include_in_liquid DESC, id').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/accounts', methods=['POST'])
def create_account():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO accounts (name,type,balance,include_in_liquid,include_in_net_worth) VALUES (?,?,?,?,?)',
            (d['name'], d.get('type','everyday'), d.get('balance',0),
             d.get('include_in_liquid',1), d.get('include_in_net_worth',1))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid, **d}), 201

@app.route('/api/accounts/<int:id>', methods=['PUT'])
def update_account(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE accounts SET name=?,type=?,balance=?,include_in_liquid=?,include_in_net_worth=? WHERE id=?',
            (d['name'], d['type'], d['balance'], d['include_in_liquid'], d['include_in_net_worth'], id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/accounts/<int:id>', methods=['DELETE'])
def delete_account(id):
    with get_db() as conn:
        conn.execute('DELETE FROM accounts WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – categories
# ─────────────────────────────────────────────

@app.route('/api/categories', methods=['GET'])
def get_categories():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM categories ORDER BY type, name').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/categories', methods=['POST'])
def create_category():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO categories (name,type,color,icon) VALUES (?,?,?,?)',
            (d['name'], d.get('type','expense'), d.get('color','#888888'), d.get('icon','💰'))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid, **d}), 201

@app.route('/api/categories/<int:id>', methods=['PUT'])
def update_category(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE categories SET name=?,type=?,color=?,icon=? WHERE id=?',
            (d['name'], d['type'], d.get('color','#888888'), d.get('icon','💰'), id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/categories/<int:id>', methods=['DELETE'])
def delete_category(id):
    with get_db() as conn:
        conn.execute('DELETE FROM categories WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – scheduled transactions
# ─────────────────────────────────────────────

@app.route('/api/scheduled', methods=['GET'])
def get_scheduled():
    with get_db() as conn:
        rows = conn.execute('''
            SELECT s.*, c.name as category_name, c.type as category_type, c.color as category_color
            FROM scheduled_transactions s
            LEFT JOIN categories c ON s.category_id = c.id
            ORDER BY c.type DESC, s.amount DESC
        ''').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/scheduled', methods=['POST'])
def create_scheduled():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO scheduled_transactions (description,amount,category_id,frequency,next_date,is_active) VALUES (?,?,?,?,?,1)',
            (d['description'], d['amount'], d.get('category_id'), d.get('frequency','monthly'), d['next_date'])
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/scheduled/<int:id>', methods=['PUT'])
def update_scheduled(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE scheduled_transactions SET description=?,amount=?,category_id=?,frequency=?,next_date=?,is_active=? WHERE id=?',
            (d['description'], d['amount'], d.get('category_id'), d['frequency'], d['next_date'], d.get('is_active',1), id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/scheduled/<int:id>', methods=['DELETE'])
def delete_scheduled(id):
    with get_db() as conn:
        conn.execute('DELETE FROM scheduled_transactions WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – actual transactions
# ─────────────────────────────────────────────

@app.route('/api/transactions', methods=['GET'])
def get_transactions():
    with get_db() as conn:
        rows = conn.execute('''
            SELECT t.*, c.name as category_name, c.color as category_color
            FROM actual_transactions t
            LEFT JOIN categories c ON t.category_id = c.id
            ORDER BY t.date DESC LIMIT 200
        ''').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/transactions', methods=['POST'])
def create_transaction():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO actual_transactions (description,amount,category_id,date,notes) VALUES (?,?,?,?,?)',
            (d['description'], d['amount'], d.get('category_id'), d.get('date', date.today().isoformat()), d.get('notes',''))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/transactions/<int:id>', methods=['DELETE'])
def delete_transaction(id):
    with get_db() as conn:
        conn.execute('DELETE FROM actual_transactions WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – investments
# ─────────────────────────────────────────────

@app.route('/api/investments', methods=['GET'])
def get_investments():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM investments ORDER BY units*current_price DESC').fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['value'] = round(d['units'] * d['current_price'], 2)
            d['cost']  = round(d['units'] * d['avg_buy_price'], 2)
            d['gain']  = round(d['value'] - d['cost'], 2)
            d['gain_pct'] = round((d['gain'] / d['cost'] * 100) if d['cost'] > 0 else 0, 2)
            d['annual_div'] = round(d['value'] * d['div_yield'] / 100, 2)
            result.append(d)
        return jsonify(result)

@app.route('/api/investments', methods=['POST'])
def create_investment():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO investments (name,ticker,units,avg_buy_price,current_price,exchange,div_yield,color) VALUES (?,?,?,?,?,?,?,?)',
            (d['name'], d.get('ticker',''), d.get('units',0), d.get('avg_buy_price',0),
             d.get('current_price',0), d.get('exchange','ASX'), d.get('div_yield',0), d.get('color','#888888'))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/investments/<int:id>', methods=['PUT'])
def update_investment(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE investments SET name=?,ticker=?,units=?,avg_buy_price=?,current_price=?,exchange=?,div_yield=?,color=? WHERE id=?',
            (d['name'], d.get('ticker',''), d['units'], d['avg_buy_price'], d['current_price'],
             d.get('exchange','ASX'), d.get('div_yield',0), d.get('color','#888888'), id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/investments/<int:id>', methods=['DELETE'])
def delete_investment(id):
    with get_db() as conn:
        conn.execute('DELETE FROM investments WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – events
# ─────────────────────────────────────────────

@app.route('/api/events', methods=['GET'])
def get_events_route():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM events ORDER BY date').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/events', methods=['POST'])
def create_event():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO events (date,description,amount,color) VALUES (?,?,?,?)',
            (d['date'], d['description'], d['amount'], d.get('color','#888888'))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/events/<int:id>', methods=['PUT'])
def update_event(id):
    d = request.json
    with get_db() as conn:
        conn.execute('UPDATE events SET date=?,description=?,amount=?,color=? WHERE id=?',
                     (d['date'], d['description'], d['amount'], d.get('color','#888888'), id))
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/events/<int:id>', methods=['DELETE'])
def delete_event(id):
    with get_db() as conn:
        conn.execute('DELETE FROM events WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – cards
# ─────────────────────────────────────────────

@app.route('/api/cards', methods=['GET'])
def get_cards():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM cards ORDER BY id').fetchall()
        return jsonify(rows_to_list(rows))

@app.route('/api/cards', methods=['POST'])
def create_card():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO cards (name,last4,credit_limit,due_day,statement_start,statement_end) VALUES (?,?,?,?,?,?)',
            (d['name'], d.get('last4',''), d.get('credit_limit',0), d.get('due_day',25),
             d.get('statement_start',1), d.get('statement_end',28))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/cards/<int:id>', methods=['PUT'])
def update_card(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE cards SET name=?,last4=?,credit_limit=?,due_day=?,statement_start=?,statement_end=? WHERE id=?',
            (d['name'], d.get('last4',''), d['credit_limit'], d['due_day'],
             d['statement_start'], d['statement_end'], id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/cards/<int:id>', methods=['DELETE'])
def delete_card(id):
    with get_db() as conn:
        conn.execute('DELETE FROM cards WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – goals
# ─────────────────────────────────────────────

@app.route('/api/goals', methods=['GET'])
def get_goals():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM goals ORDER BY id').fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['progress'] = round(d['current_amount'] / d['target_amount'] * 100 if d['target_amount'] > 0 else 100, 1)
            d['reached'] = d['current_amount'] >= d['target_amount']
            result.append(d)
        return jsonify(result)

@app.route('/api/goals', methods=['POST'])
def create_goal():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO goals (name,target_amount,current_amount,color,icon) VALUES (?,?,?,?,?)',
            (d['name'], d['target_amount'], d.get('current_amount',0), d.get('color','#2d6a4f'), d.get('icon','🎯'))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/goals/<int:id>', methods=['PUT'])
def update_goal(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE goals SET name=?,target_amount=?,current_amount=?,color=?,icon=? WHERE id=?',
            (d['name'], d['target_amount'], d['current_amount'], d.get('color','#2d6a4f'), d.get('icon','🎯'), id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/goals/<int:id>', methods=['DELETE'])
def delete_goal(id):
    with get_db() as conn:
        conn.execute('DELETE FROM goals WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

# ─────────────────────────────────────────────
# Routes – projections
# ─────────────────────────────────────────────

@app.route('/api/projections')
def projections():
    months = int(request.args.get('months', 24))
    data = calculate_projections(months)
    with get_db() as conn:
        net_worth = conn.execute('SELECT SUM(balance) FROM accounts WHERE include_in_net_worth=1').fetchone()[0] or 0
    total_income  = sum(r['income'] for r in data[1:])
    total_expenses= sum(r['expenses'] for r in data[1:])
    avg_net       = sum(r['net'] for r in data[1:]) / max(len(data)-1, 1)
    return jsonify({
        'rows': data,
        'summary': {
            'total_income':   round(total_income, 2),
            'total_expenses': round(total_expenses, 2),
            'avg_net_per_month': round(avg_net, 2),
            'net_worth':      round(net_worth, 2),
        }
    })

# ─────────────────────────────────────────────
# Routes – scenarios
# ─────────────────────────────────────────────

@app.route('/api/scenarios', methods=['GET'])
def get_scenarios():
    with get_db() as conn:
        rows = conn.execute('SELECT * FROM scenarios ORDER BY id').fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['changes'] = json.loads(d['changes'])
            result.append(d)
        return jsonify(result)

@app.route('/api/scenarios', methods=['POST'])
def create_scenario():
    d = request.json
    with get_db() as conn:
        cur = conn.execute(
            'INSERT INTO scenarios (name,description,color,changes) VALUES (?,?,?,?)',
            (d['name'], d.get('description',''), d.get('color','#e74c3c'), json.dumps(d.get('changes',[])))
        )
        conn.commit()
        return jsonify({'id': cur.lastrowid}), 201

@app.route('/api/scenarios/<int:id>', methods=['PUT'])
def update_scenario(id):
    d = request.json
    with get_db() as conn:
        conn.execute(
            'UPDATE scenarios SET name=?,description=?,color=?,changes=? WHERE id=?',
            (d['name'], d.get('description',''), d.get('color','#e74c3c'), json.dumps(d.get('changes',[])), id)
        )
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/scenarios/<int:id>', methods=['DELETE'])
def delete_scenario(id):
    with get_db() as conn:
        conn.execute('DELETE FROM scenarios WHERE id=?', (id,))
        conn.commit()
        return jsonify({'ok': True})

@app.route('/api/scenarios/<int:id>/project')
def project_scenario(id):
    with get_db() as conn:
        row = conn.execute('SELECT * FROM scenarios WHERE id=?', (id,)).fetchone()
    if not row:
        return jsonify({'error': 'Not found'}), 404
    changes = json.loads(row['changes'])
    baseline = calculate_projections(24)
    scenario = calculate_projections(24, scenario_changes=changes)
    return jsonify({'baseline': baseline, 'scenario': scenario})

# ─────────────────────────────────────────────
# Routes – export / import
# ─────────────────────────────────────────────

@app.route('/api/export')
def export_data():
    with get_db() as conn:
        tables = ['accounts','categories','scheduled_transactions','actual_transactions',
                  'investments','events','cards','goals','scenarios','settings']
        data = {}
        for t in tables:
            rows = conn.execute(f'SELECT * FROM {t}').fetchall()
            data[t] = rows_to_list(rows)
    buf = io.BytesIO(json.dumps(data, indent=2).encode('utf-8'))
    buf.seek(0)
    return send_file(buf, mimetype='application/json',
                     as_attachment=True,
                     download_name=f'moneyjar_export_{date.today()}.json')

@app.route('/api/import', methods=['POST'])
def import_data():
    data = request.json
    tables = ['accounts','categories','scheduled_transactions','actual_transactions',
              'investments','events','cards','goals','scenarios','settings']
    with get_db() as conn:
        for t in tables:
            if t in data:
                conn.execute(f'DELETE FROM {t}')
                if data[t]:
                    cols = data[t][0].keys()
                    ph = ','.join('?' * len(cols))
                    col_str = ','.join(cols)
                    conn.executemany(
                        f'INSERT OR REPLACE INTO {t} ({col_str}) VALUES ({ph})',
                        [list(r.values()) for r in data[t]]
                    )
        conn.commit()
    return jsonify({'ok': True, 'message': 'Data imported successfully'})

# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    print('\n🫙 MoneyJar is running!')
    print('   Open http://localhost:5050 in your browser\n')
    app.run(debug=True, port=5050, host='0.0.0.0')
