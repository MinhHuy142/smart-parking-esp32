# MicroPython ESP32 / Thonny - 3 HC-SR04, 3 LED, KHONG CO COI.
# Wi-Fi va token duoc giu nguyen tu ban ban gui dang chay duoc.
WIFI_SSID = "123456"
WIFI_PASSWORD = "bar456789"
TB_TOKEN = 'CKHwbc2vfBcjHtXf9KBW'

# P1: TRIG D25, ECHO D26, LED D5.
# P2: TRIG D18, ECHO D19, LED D27.
# P3: TRIG D21, ECHO D22, LED D14.
# Moi ECHO -> 1k -> nut chung -> GPIO ECHO; nut chung -> 2k -> GND.
# Moi LED co dien tro RIENG 220/330 ohm, chan ngan -> GND.
# <=3 cm: LED cua o do sang 3 giay mot lan. >=5 cm: cho phep bao lai.
# >30 cm: bo qua vat the o xa va ep AI ve EMPTY; van do dinh ky de phat hien xe toi.
# P1/P2/P3 van hien DA CO XE khi LED tat neu xe con o gan.
# Logic nguong nay chua phai mo hinh AI.

import socket
import struct
import json
import network
import machine
import ubinascii
from machine import Pin, time_pulse_us
from time import ticks_ms, ticks_diff, ticks_add, sleep_ms, sleep_us

TB_HOST = "mqtt.thingsboard.cloud"	
TB_PORT = 1883
TOPIC = b"v1/devices/me/telemetry"
NGUONG_CM = 17
LUI_RA_CM = 19
GIOI_HAN_CM = 30
LED_MS = 3000
GUI_MOI_MS = 1000


def mqtt_string(value):
    return struct.pack("!H", len(value)) + value


def mqtt_length(n):
    result = bytearray()
    while True:
        b = n & 127
        n >>= 7
        result.append(b | (128 if n else 0))
        if not n:
            return result


class MQTT:
    # MQTT 3.1.1: token la username; QoS 1 cho phep xac nhan PUBACK.
    # Khong can cai them umqtt.simple hay thu vien khac.
    def __init__(self):
        self.sock = None
        self.pid = 0

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def write_all(self, data):
        view = memoryview(data)
        done = 0
        while done < len(view):
            n = self.sock.write(view[done:])
            if not n:
                raise OSError("MQTT: mat ket noi khi gui")
            done += n

    def read_exact(self, n):
        data = bytearray()
        while len(data) < n:
            piece = self.sock.read(n - len(data))
            if not piece:
                raise OSError("MQTT: mat ket noi/het thoi gian cho")
            data.extend(piece)
        return data

    def packet(self, header, body):
        self.write_all(bytes((header,)) + bytes(mqtt_length(len(body))) + body)

    def read_packet(self):
        header = self.read_exact(1)[0]
        size = 0
        multiplier = 1
        for _ in range(4):
            digit = self.read_exact(1)[0]
            size += (digit & 127) * multiplier
            if not digit & 128:
                if size > 2048:
                    raise OSError("MQTT: ban tin qua lon")
                return header, self.read_exact(size)
            multiplier *= 128
        raise OSError("MQTT: do dai khong hop le")

    def connect(self):
        self.close()
        self.sock = socket.socket()
        self.sock.settimeout(3)
        address = socket.getaddrinfo(TB_HOST, TB_PORT, socket.AF_INET, socket.SOCK_STREAM)[0][-1]
        self.sock.connect(address)
        client_id = b"parking-" + ubinascii.hexlify(machine.unique_id())
        # Clean session + will QoS1 + username/password. Keepalive 30 s.
        body = b"\x00\x04MQTT\x04\xce\x00\x1e"
        body += mqtt_string(client_id)
        body += mqtt_string(TOPIC) + mqtt_string(b'{"online":false}')
        body += mqtt_string(TB_TOKEN.encode()) + mqtt_string(b"")
        self.packet(0x10, body)
        header, response = self.read_packet()
        if header != 0x20 or len(response) != 2 or response[1] != 0:
            raise OSError("MQTT tu choi ket noi; kiem tra token/host")

    def publish(self, payload):
        self.pid = self.pid % 65535 + 1
        body = mqtt_string(TOPIC) + struct.pack("!H", self.pid)
        body += json.dumps(payload).encode()
        self.packet(0x32, body)
        header, response = self.read_packet()
        if header != 0x40 or bytes(response) != struct.pack("!H", self.pid):
            raise OSError("MQTT chua xac nhan ban tin")


TEN_TRANG_THAI = {
    "free": "TRỐNG",
    "occupied": "ĐÃ CÓ XE",
    "error": "LỖI CẢM BIẾN",
}

# Moi lan chi kich mot cam bien. Cho hon 60 ms truoc lan kich tiep.
NGHI_GIUA_CAM_BIEN_MS = 70


class Parking:
    def __init__(self, name, trig_pin, echo_pin, led_pin):
        self.name = name
        self.trig = Pin(trig_pin, Pin.OUT, value=0)
        self.echo = Pin(echo_pin, Pin.IN)
        self.led = Pin(led_pin, Pin.OUT, value=0)
        self.cm = None
        self.pulse = -2
        self.status = "error"
        self.occupied = False
        self.armed = True
        self.near_count = 0
        self.led_start = None
        self.next_read = ticks_ms()
        self.last_print = None
        self.ai_history = []
        self.ai_previous_cm = None
        self.ai_label = "WAITING"
        self.ai_delta = 0.0
        self.ai_variation = 0.0

    def text(self):
        return TEN_TRANG_THAI[self.status]

    def tick(self, now):
        if self.led_start is not None and ticks_diff(now, self.led_start) >= LED_MS:
            self.led.value(0)
            self.led_start = None
            print("%s | HẾT 3 GIÂY - ĐÈN TẮT | %s" % (self.name, self.text()))

    def update(self, cm, pulse, now):
        previous = self.status
        self.cm, self.pulse = cm, pulse
        if cm is not None:
            if self.ai_previous_cm is None:
                self.ai_delta = 0.0
            else:
                self.ai_delta = cm - self.ai_previous_cm
            self.ai_previous_cm = cm
            self.ai_history.append(cm)
            if len(self.ai_history) > 3:
                self.ai_history.pop(0)
            if len(self.ai_history) < 2:
                self.ai_variation = 0.0
            else:
                avg = sum(self.ai_history) / len(self.ai_history)
                total = 0.0
                for value in self.ai_history:
                    diff = value - avg
                    total += diff * diff
                self.ai_variation = (total / (len(self.ai_history) - 1)) ** 0.5
            self.ai_label = decision_tree_predict(self.name, cm, self.ai_delta, self.ai_variation)
        if cm is None:
            self.status = "error"
            self.near_count = 0
        else:
            if cm >= LUI_RA_CM:
                self.occupied = False
                self.armed = True
                self.near_count = 0
            elif cm <= NGUONG_CM:
                self.occupied = True
                self.near_count += 1
                if self.armed and self.near_count >= 2 and self.led_start is None:
                    self.led.value(1)
                    self.led_start = now
                    self.armed = False
                    self.near_count = 0
                    print("%s | XE TỚI GẦN - ĐÈN SÁNG 3 GIÂY." % self.name)
            else:
                self.near_count = 0
            self.status = "occupied" if self.occupied else "free"

        if previous != self.status or self.last_print is None or ticks_diff(now, self.last_print) >= 700:
            if cm is None:
                print("%s | KHÔNG ĐO ĐƯỢC | ECHO=%d" % (self.name, pulse))
            elif cm > GIOI_HAN_CM:
                print("%s | TRỐNG | Ngoài 30 cm - bỏ qua cảnh báo." % self.name)
            else:
                print("%s | %.1f cm | %s" % (self.name, cm, self.text()))
            self.last_print = now
        self.next_read = ticks_add(now, 500 if cm is not None and cm > GIOI_HAN_CM else 200)


def make_payload(sensors, uptime_s, sequence):
    data = {
        "online": True, "sequence": sequence, "uptime_s": int(uptime_s),
        "threshold_cm": NGUONG_CM, "release_cm": LUI_RA_CM,
        "ignore_beyond_cm": GIOI_HAN_CM,
        "total_slots": 3, "configured_slots": 3, "not_configured_slots": 0,
        "free_slots": 0, "occupied_slots": 0, "fault_slots": 0,
    }
    counters = {"free": "free_slots", "occupied": "occupied_slots", "error": "fault_slots"}
    for sensor in sensors:
        prefix = sensor.name.lower()
        # Giu ma noi bo de dashboard cu tiep tuc doc duoc; them nhan tieng Viet.
        data[prefix + "_status"] = sensor.status
        data[prefix + "_status_text"] = sensor.text()
        data[prefix + "_ai_class"] = sensor.ai_label
        data[prefix + "_ai_delta"] = round(sensor.ai_delta, 2)
        data[prefix + "_ai_variation"] = round(sensor.ai_variation, 2)
        data[prefix + "_valid"] = sensor.cm is not None
        data[prefix + "_pulse_us"] = sensor.pulse
        data[prefix + "_led"] = bool(sensor.led.value())
        data[prefix + "_in_range"] = sensor.cm is not None and sensor.cm <= GIOI_HAN_CM
        if sensor.cm is not None:
            data[prefix + "_distance_cm"] = round(sensor.cm, 1)
        data[counters[sensor.status]] += 1
    return data


def do_khoang_cach(trig, echo):
    # Giu nguyen cach do tu ban da chay duoc.
    trig.value(0)
    sleep_us(5)
    trig.value(1)
    sleep_us(10)
    trig.value(0)
    pulse = time_pulse_us(echo, 1, 30000)
    if pulse <= 0:
        return None, pulse
    cm = pulse / 58.0
    return (cm if 2 <= cm <= 400 else None), pulse


# Decision Tree duoc chuyen tu sklearn sang if/else de chay truc tiep tren ESP32 MicroPython.
def decision_tree_predict(slot, distance_cm, delta, variation):
    # Chan cung pham vi: vat the xa hon 30 cm khong duoc dua vao AI.
    # Dieu nay ngan nguoi/vat the o xa bi nhan nham la PASSING.
    if distance_cm > GIOI_HAN_CM:
        return 'EMPTY'
    is_p1 = 1 if slot == "P1" else 0
    is_p2 = 1 if slot == "P2" else 0
    is_p3 = 1 if slot == "P3" else 0
    if distance_cm <= 17.20:
        if variation <= 0.73:
            if variation <= 0.12:
                if is_p1 <= 0.50:
                    if distance_cm <= 3.15:
                        return 'PARKED'
                    else:
                        if distance_cm <= 3.95:
                            return 'PARKED'
                        else:
                            return 'PARKED'
                else:
                    if distance_cm <= 2.85:
                        if distance_cm <= 2.05:
                            return 'ENTERING'
                        else:
                            return 'ENTERING'
                    else:
                        if distance_cm <= 4.15:
                            return 'PARKED'
                        else:
                            return 'PARKED'
            else:
                if variation <= 0.52:
                    if variation <= 0.27:
                        if distance_cm <= 2.85:
                            return 'ENTERING'
                        else:
                            return 'PARKED'
                    else:
                        if distance_cm <= 2.50:
                            return 'ENTERING'
                        else:
                            return 'ENTERING'
                else:
                    if distance_cm <= 7.55:
                        if variation <= 0.64:
                            return 'PARKED'
                        else:
                            return 'PARKED'
                    else:
                        return 'ENTERING'
        else:
            if variation <= 0.78:
                if is_p1 <= 0.50:
                    return 'ENTERING'
                else:
                    if delta <= 0.15:
                        if distance_cm <= 2.50:
                            return 'PARKED'
                        else:
                            return 'PARKED'
                    else:
                        return 'ENTERING'
            else:
                if distance_cm <= 16.75:
                    if variation <= 1.24:
                        if distance_cm <= 4.75:
                            return 'ENTERING'
                        else:
                            return 'ENTERING'
                    else:
                        return 'ENTERING'
                else:
                    if delta <= -0.65:
                        return 'ENTERING'
                    else:
                        if distance_cm <= 16.90:
                            return 'ENTERING'
                        else:
                            return 'ENTERING'
    else:
        if variation <= 0.65:
            if distance_cm <= 82.75:
                if distance_cm <= 51.45:
                    if distance_cm <= 48.35:
                        if distance_cm <= 44.10:
                            return 'ENTERING'
                        else:
                            return 'EMPTY'
                    else:
                        if distance_cm <= 51.10:
                            return 'PASSING'
                        else:
                            return 'PASSING'
                else:
                    if distance_cm <= 82.15:
                        if distance_cm <= 54.15:
                            return 'EMPTY'
                        else:
                            return 'EMPTY'
                    else:
                        if is_p3 <= 0.50:
                            return 'EMPTY'
                        else:
                            return 'PASSING'
            else:
                return 'PASSING'
        else:
            if variation <= 11.31:
                if distance_cm <= 45.90:
                    if is_p1 <= 0.50:
                        if delta <= -9.80:
                            return 'ENTERING'
                        else:
                            return 'PASSING'
                    else:
                        if variation <= 3.34:
                            return 'PASSING'
                        else:
                            return 'ENTERING'
                else:
                    if variation <= 1.65:
                        if distance_cm <= 51.10:
                            return 'PASSING'
                        else:
                            return 'PASSING'
                    else:
                        if variation <= 7.91:
                            return 'EMPTY'
                        else:
                            return 'PASSING'
            else:
                if variation <= 12.90:
                    if variation <= 12.73:
                        if variation <= 12.30:
                            return 'PASSING'
                        else:
                            return 'PASSING'
                    else:
                        return 'ENTERING'
                else:
                    if distance_cm <= 73.40:
                        if is_p2 <= 0.50:
                            return 'PASSING'
                        else:
                            return 'PASSING'
                    else:
                        return 'PASSING'


def main():
    sensors = [
        Parking("P1", 25, 26, 5),
        Parking("P2", 18, 19, 27),
        Parking("P3", 21, 22, 14),
    ]
    mqtt = None
    wlan = network.WLAN(network.STA_IF)
    try:
        for _ in range(3):
            for sensor in sensors:
                sensor.led.value(1)
            sleep_ms(200)
            for sensor in sensors:
                sensor.led.value(0)
            sleep_ms(200)
        configured = bool(TB_TOKEN) and WIFI_SSID != "DIEN_TEN_WIFI" and WIFI_PASSWORD != "DIEN_MAT_KHAU_WIFI"
        wlan.active(configured)
        if not configured:
            print("CHƯA ĐIỀN WI-FI/TOKEN: vẫn đo và bật đèn, chưa gửi ThingsBoard.")
        print("P1: TRIG=D25 | ECHO=D26 | LED=D5")
        print("P2: TRIG=D18 | ECHO=D19 | LED=D27")
        print("P3: TRIG=D21 | ECHO=D22 | LED=D14")
        print("KHÔNG CÓ CÒI | NGƯỠNG BẬT ĐÈN 17 cm | NHẢ RESET 19 cm | AI: DECISION TREE")
        print("AI phân loại: EMPTY / ENTERING / PARKED / PASSING (gửi kèm telemetry _ai_class).")
        now = ticks_ms()
        for sensor in sensors:
            sensor.next_read = now
        next_sample = next_wifi = next_mqtt = next_send = now
        wifi_started = None
        last_clock = now
        uptime_ms = 0
        sequence = 0
        sensor_index = 0
        last_statuses = None
        wifi_ok = False

        while True:
            now = ticks_ms()
            uptime_ms += ticks_diff(now, last_clock)
            last_clock = now
            for sensor in sensors:
                sensor.tick(now)

            if ticks_diff(now, next_sample) >= 0:
                sensor = sensors[sensor_index]
                sensor_index = (sensor_index + 1) % len(sensors)
                if ticks_diff(now, sensor.next_read) >= 0:
                    cm, pulse = do_khoang_cach(sensor.trig, sensor.echo)
                    sensor.update(cm, pulse, ticks_ms())
                next_sample = ticks_add(ticks_ms(), NGHI_GIUA_CAM_BIEN_MS)

            statuses = tuple(sensor.status for sensor in sensors)
            if statuses != last_statuses:
                next_send = ticks_ms()
                last_statuses = statuses

            # Gui MQTT ca khi LED dang sang; khong de LED lam dung telemetry.
            if configured:
                now = ticks_ms()
                connected = wlan.isconnected()
                if not connected:
                    if mqtt is not None:
                        mqtt.close()
                        mqtt = None
                    if wifi_ok:
                        print("MẤT WI-FI - vẫn đo và điều khiển đèn.")
                    wifi_ok = False
                    if wifi_started is not None and ticks_diff(now, wifi_started) >= 15000:
                        wlan.disconnect()
                        wifi_started = None
                        next_wifi = ticks_add(now, 5000)
                        print("Wi-Fi chưa kết nối. Kiểm tra tên/mật khẩu và Wi-Fi 2.4 GHz.")
                    if wifi_started is None and ticks_diff(now, next_wifi) >= 0:
                        try:
                            wlan.connect(WIFI_SSID, WIFI_PASSWORD)
                            wifi_started = now
                            print("Đang kết nối Wi-Fi...")
                        except OSError:
                            next_wifi = ticks_add(ticks_ms(), 5000)
                            print("Lỗi Wi-Fi - thử lại sau 5 giây.")
                else:
                    wifi_started = None
                    if not wifi_ok:
                        print("ĐÃ KẾT NỐI WI-FI.")
                        next_mqtt = now
                    wifi_ok = True
                    if mqtt is None and ticks_diff(now, next_mqtt) >= 0:
                        candidate = MQTT()
                        try:
                            candidate.connect()
                            mqtt = candidate
                            next_send = ticks_ms()
                            print("ĐÃ KẾT NỐI THINGSBOARD. Dùng thiết bị gắn với token đã điền.")
                        except Exception:
                            candidate.close()
                            next_mqtt = ticks_add(ticks_ms(), 5000)
                            print("Chưa kết nối ThingsBoard: kiểm tra mạng, host và token.")
                    if mqtt is not None and ticks_diff(ticks_ms(), next_send) >= 0:
                        try:
                            mqtt.publish(make_payload(sensors, uptime_ms // 1000, sequence + 1))
                            sequence += 1
                            print("Đã gửi #%d, MQTT đã xác nhận | %s" % (
                                sequence, " | ".join(sensor.name + "=" + sensor.text() for sensor in sensors)))
                            next_send = ticks_add(ticks_ms(), GUI_MOI_MS)
                        except Exception:
                            mqtt.close()
                            mqtt = None
                            next_mqtt = ticks_add(ticks_ms(), 5000)
                            print("GỬI LỖI - chưa xác nhận, sẽ kết nối lại.")
            sleep_ms(10)
    except KeyboardInterrupt:
        print("Đã dừng chương trình.")
    finally:
        for sensor in sensors:
            sensor.led.value(0)
            sensor.trig.value(0)
        if mqtt is not None:
            try:
                mqtt.publish({"online": False})
            except Exception:
                pass
            mqtt.close()


if __name__ == "__main__":
    main()

