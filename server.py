import json
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import db

PORT = 5938
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _send_static(self, filepath):
        try:
            with open(filepath, "rb") as f:
                content = f.read()
            ext = os.path.splitext(filepath)[1]
            ct = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                  ".css": "text/css; charset=utf-8"}.get(ext, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except FileNotFoundError:
            self.send_error(404)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._send_static(os.path.join(STATIC_DIR, "index.html"))
            return

        if path == "/api/members":
            self._send_json({"ok": True, "data": db.list_members()})
            return

        if path == "/api/activities":
            self._send_json({"ok": True, "data": db.list_activities()})
            return

        if path.startswith("/api/members/") and path.endswith("/records"):
            mid = int(path.split("/")[3])
            self._send_json({"ok": True, "data": db.get_point_records(mid)})
            return

        if path.startswith("/api/members/"):
            mid = int(path.split("/")[3])
            m = db.get_member_by_id(mid)
            if m:
                self._send_json({"ok": True, "data": m})
            else:
                self._send_json({"ok": False, "error": "会员不存在"}, 404)
            return

        if path.startswith("/api/activities/") and path.endswith("/checkins"):
            aid = int(path.split("/")[3])
            self._send_json({"ok": True, "data": db.get_checkins_by_activity(aid)})
            return

        if path == "/api/stats/monthly":
            self._send_json({"ok": True, "data": db.get_monthly_stats()})
            return

        if path.startswith("/api/"):
            self._send_json({"ok": False, "error": "接口不存在"}, 404)
            return

        fp = os.path.join(STATIC_DIR, path.lstrip("/"))
        if os.path.isfile(fp):
            self._send_static(fp)
            return

        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/members":
            body = self._read_body()
            nickname = body.get("nickname", "").strip()
            phone = body.get("phone", "").strip()
            if not nickname or not phone:
                self._send_json({"ok": False, "error": "昵称和手机号不能为空"}, 400)
                return
            mid = db.add_member(nickname, phone)
            self._send_json({"ok": True, "data": {"id": mid}}, 201)
            return

        if path == "/api/activities":
            body = self._read_body()
            name = body.get("name", "").strip()
            date = body.get("date", "").strip()
            atype = body.get("type", "").strip()
            reward = body.get("reward_points")
            if not name or not date or not atype:
                self._send_json({"ok": False, "error": "活动名、日期、类型不能为空"}, 400)
                return
            try:
                reward = int(reward)
                if reward <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": "积分奖励必须为正整数"}, 400)
                return
            if atype not in db.VALID_TYPES:
                self._send_json({"ok": False, "error": "无效的活动类型"}, 400)
                return
            aid, err = db.add_activity(name, date, atype, reward)
            if err:
                self._send_json({"ok": False, "error": err}, 400)
                return
            self._send_json({"ok": True, "data": {"id": aid}}, 201)
            return

        if path == "/api/checkins":
            body = self._read_body()
            member_id = body.get("member_id")
            activity_id = body.get("activity_id")
            if member_id is None or activity_id is None:
                self._send_json({"ok": False, "error": "会员和活动不能为空"}, 400)
                return
            reward, err = db.checkin(int(member_id), int(activity_id))
            if err:
                self._send_json({"ok": False, "error": err}, 400)
                return
            self._send_json({"ok": True, "data": {"reward": reward}}, 201)
            return

        if path == "/api/exchanges":
            body = self._read_body()
            member_id = body.get("member_id")
            prize_name = body.get("prize_name", "").strip()
            points_cost = body.get("points_cost")
            if not member_id or not prize_name:
                self._send_json({"ok": False, "error": "会员和奖品名不能为空"}, 400)
                return
            try:
                points_cost = int(points_cost)
                if points_cost <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": "兑换积分必须为正整数"}, 400)
                return
            result, err = db.exchange(int(member_id), prize_name, points_cost)
            if err:
                self._send_json({"ok": False, "error": err, "shortage": result}, 400)
                return
            self._send_json({"ok": True, "data": {"deducted": result}}, 201)
            return

        self._send_json({"ok": False, "error": "接口不存在"}, 404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/members/"):
            try:
                mid = int(path.split("/")[3])
            except (IndexError, ValueError):
                self._send_json({"ok": False, "error": "无效ID"}, 400)
                return
            n = db.delete_member(mid)
            if n == 0:
                self._send_json({"ok": False, "error": "会员不存在"}, 404)
                return
            self._send_json({"ok": True})
            return

        if path.startswith("/api/activities/"):
            try:
                aid = int(path.split("/")[3])
            except (IndexError, ValueError):
                self._send_json({"ok": False, "error": "无效ID"}, 400)
                return
            n = db.delete_activity(aid)
            if n == 0:
                self._send_json({"ok": False, "error": "活动不存在"}, 404)
                return
            self._send_json({"ok": True})
            return

        self._send_json({"ok": False, "error": "接口不存在"}, 404)


def main():
    db.init_db()
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"棋牌社积分管理系统已启动: http://localhost:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
        server.server_close()


if __name__ == "__main__":
    main()
