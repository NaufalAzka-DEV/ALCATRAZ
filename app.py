from flask import Flask, jsonify, request, render_template 
from flask_cors import CORS
import sqlite3
import time
import threading
from datetime import datetime

app = Flask(__name__)
CORS(app)
DB_PATH = 'database.db'

# --- DATA STRUCTURE: MAX-HEAP ---
class IncidentHeap:
    def __init__(self): self.heap = []
    def push(self, item):
        self.heap.append(item)
        self._bubble_up(len(self.heap) - 1)
    def _bubble_up(self, i):
        while i > 0:
            p = (i - 1) // 2
            if self.heap[i]['prio'] > self.heap[p]['prio']:
                self.heap[i], self.heap[p] = self.heap[p], self.heap[i]
                i = p
            else: break
    def remove_by_id(self, inc_id):
        self.heap = [x for x in self.heap if x['id'] != inc_id]
    def get_sorted(self):
        return sorted(self.heap, key=lambda x: -x['prio'])
    def size(self): return len(self.heap)

incident_queue = IncidentHeap()

# --- AGENCY RESOURCE DATA ---
resources = {
    "Medical Emergency": {
        "units": 19, "active": 0, "phone": "119-ALC-MED", "performance": "92%",
        "staff_count": 16,
        "db": "ICU: 2 Ready | IGD: 5 Bed",
        "staff_list": ["Dr. Arini (Sp.Bedah)", "Dr. Bowo", "Ners Dian", "Ners Eko", "Dr.Kemal",
                       "Dr.Tutut", "Dr.WIjaya", "Dr.Iskandar", "Dr.Kilo", "Dr.Luke",
                       "Dr.Fulan", "Dr.Yunus", "Dr.Jamil", "Dr.Lio", "Dr.Poli", "Dr.Tio"]
    },
    "Fire Incident": {
        "units": 10, "active": 0, "phone": "113-ALC-FIRE", "performance": "95%",
        "staff_count": 10,
        "db": "Water: 8000L | Hydrant: OK",
        "staff_list": ["Bayu Sasmita", "Gita Juweti", "Hanarok", "Ivan Alexander", "Dadan Bacem",
                       "Irfan Bacchdiem", "Juwita Iskandar", "Julio Yunus", "Nas Anoez", "Kamil Yanuar"]
    },
    "Social Riot": {
        "units": 20, "active": 0, "phone": "110-ALC-POL", "performance": "87%",
        "staff_count": 10,
        "db": "Status: High Alert",
        "staff_list": ["AKBP Raka", "AKBP Dewi", "Kompol Budi", "AKP Siti", "Kompol Haji",
                       "AKP Nune", "AKBP Jonas", "AKBP Andri", "Kompol Kiki", "AKBP Anton"],
        "prisoners": [
            {"name": "Budi H.", "case": "Cyber Fraud", "dur": "2 Thn"},
            {"name": "Andi S.", "case": "Aggravated Assault", "dur": "5 Thn"},
            {"name": "Clara S.", "case": "Money Laundering", "dur": "3 Thn"},
            {"name": "Aubrey J.", "case": "Drug Dealer", "dur": "10 Thn"},
            {"name": "Pablo Escobar", "case": "Drug Dealer", "dur": "5 Thn"},
            {"name": "Riza Chalid", "case": "Kerosene Mafia", "dur": "16 Thn"},
            {"name": "Iwan Kurniawan", "case": "Embezzlement of Credit Funds", "dur": "10 Thn"}
        ]
    },
    "Natural Disaster": {
        "units": 19, "active": 0, "phone": "117-ALC-BPBD", "performance": "90%",
        "staff_count": 8,
        "db": "Shelter: 2 Open | Boat: 4",
        "staff_list": ["Jaya", "Lina", "Miko", "Bayu", "Ilham", "Andi", "Mono", "Mail"]
    }
}

# --- AUTO-DISPATCH TIMER ---
# Tracks dispatching timers: {incident_id: (timer_thread, dispatch_at_timestamp)}
dispatch_timers = {}
DISPATCH_DELAY_SECONDS = 30  # P1-P3 auto-transition to HANDLING after 30s

def auto_promote_to_handling(inc_id):
    """Promote a DISPATCHING incident to HANDLING after delay."""
    try:
        conn = sqlite3.connect(DB_PATH)
        row = conn.execute(
            "SELECT status, type FROM incidents WHERE id=?", (inc_id,)
        ).fetchone()
        if row and row[0] == 'DISPATCHING':
            res = resources.get(row[1])
            if res and res['active'] < res['units']:
                res['active'] += 1
            conn.execute(
                "UPDATE incidents SET status='HANDLING' WHERE id=?", (inc_id,)
            )
            conn.commit()
        conn.close()
    except Exception as e:
        print(f"Auto-promote error for {inc_id}: {e}")
    finally:
        dispatch_timers.pop(inc_id, None)

def schedule_dispatch(inc_id, delay=DISPATCH_DELAY_SECONDS):
    """Schedule auto-promotion from DISPATCHING -> HANDLING."""
    t = threading.Timer(delay, auto_promote_to_handling, args=[inc_id])
    t.daemon = True
    t.start()
    dispatch_timers[inc_id] = {
        "timer": t,
        "dispatch_at": time.time() + delay
    }

# --- DATABASE INIT ---
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''CREATE TABLE IF NOT EXISTS incidents (
        id TEXT PRIMARY KEY,
        type TEXT,
        loc TEXT,
        prio INTEGER,
        status TEXT,
        agency TEXT,
        contact TEXT,
        eta TEXT,
        unit TEXT,
        db_info TEXT,
        desc TEXT,
        time TEXT
    )''')
    conn.commit()
    conn.close()

# --- ROUTES ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/incidents/report', methods=['POST'])
def report():
    data = request.json
    inc_id = f"ALC-{int(time.time() * 1000) % 10000000000}"
    res = resources.get(data['type'], resources["Social Riot"])
    prio = int(data.get('priority', 3))

    if res['active'] < res['units']:
        if prio >= 4:
            # High priority: immediately HANDLING
            status = "HANDLING"
            res['active'] += 1
        else:
            # Low-medium priority: DISPATCHING, then auto-promote
            status = "DISPATCHING"
    else:
        status = "QUEUED"

    base_eta = 3 if prio >= 4 else 8
    eta = f"{base_eta + (incident_queue.size() * 2)} Mins"

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO incidents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (inc_id, data['type'], data['location'], prio, status,
         data['type'], res['phone'], eta, "ALC-Unit-01", res['db'],
         data.get('description', ''), datetime.now().strftime("%H:%M:%S"))
    )
    conn.commit()
    conn.close()

    incident_queue.push({'id': inc_id, 'prio': prio, 'type': data['type']})

    # Schedule auto-promotion for DISPATCHING incidents
    if status == "DISPATCHING":
        schedule_dispatch(inc_id)

    return jsonify({"status": "success", "id": inc_id})

@app.route('/api/incidents/active', methods=['GET'])
def get_active():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM incidents WHERE status != 'RESOLVED' ORDER BY prio DESC"
    ).fetchall()
    conn.close()

    result = []
    now = time.time()
    for r in rows:
        row = dict(r)
        # Attach dispatch countdown if applicable
        if row['id'] in dispatch_timers:
            remaining = max(0, dispatch_timers[row['id']]['dispatch_at'] - now)
            row['dispatch_countdown'] = int(remaining)
        else:
            row['dispatch_countdown'] = None
        result.append(row)
    return jsonify(result)

@app.route('/api/incidents/queue_list', methods=['GET'])
def get_queue():
    return jsonify(incident_queue.get_sorted())

@app.route('/api/incidents/history', methods=['GET'])
def get_history():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM incidents WHERE status = 'RESOLVED' ORDER BY time DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/incidents/resolve', methods=['POST'])
def resolve():
    data = request.json
    inc_id = data['id']

    # Cancel dispatch timer if exists
    if inc_id in dispatch_timers:
        dispatch_timers[inc_id]['timer'].cancel()
        dispatch_timers.pop(inc_id, None)

    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT type, status FROM incidents WHERE id=?", (inc_id,)).fetchone()
    if row:
        res = resources.get(row[0])
        if res and row[1] == 'HANDLING':
            res['active'] = max(0, res['active'] - 1)
    conn.execute("UPDATE incidents SET status = 'RESOLVED' WHERE id = ?", (inc_id,))
    conn.commit()
    conn.close()

    incident_queue.remove_by_id(inc_id)
    return jsonify({"status": "ok"})

@app.route('/api/agencies/stats', methods=['GET'])
def get_agency_stats():
    return jsonify(resources)

@app.route('/api/system/status', methods=['GET'])
def system_status():
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
    active = conn.execute("SELECT COUNT(*) FROM incidents WHERE status != 'RESOLVED'").fetchone()[0]
    resolved = conn.execute("SELECT COUNT(*) FROM incidents WHERE status = 'RESOLVED'").fetchone()[0]
    conn.close()
    return jsonify({
        "total": total,
        "active": active,
        "resolved": resolved,
        "queued": incident_queue.size()
    })

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)