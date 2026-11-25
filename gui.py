"""
main.py - Główny punkt wejścia aplikacji SCADA (PySide6).
Zarządza oknem głównym, połączeniem szeregowym RS485 (Modbus RTU)
oraz montażem zakładek z wstrzykiwaniem uchwytów komunikacyjnych.
"""

import sys
import os
import json
import struct
import serial.tools.list_ports
from pymodbus.client import ModbusSerialClient

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QPushButton, QLabel, QComboBox, QMessageBox, QFrame
)

# Warstwa GUI i komunikacji
from tabs.service_tab import ServiceTab
from communication.ModbusWorker import ModbusWorker
from communication.DeviceHandle import DeviceHandle


# ATRAPA KLIENTA (Działa automatycznie przy wyborze opcji SYMULATOR)

class DummyModbusClient:
    """Emuluje pamięć rejestrów Modbus, gdy brak fizycznego konwertera RS-485."""
    def __init__(self):
        self.registers = {
            104: 1301,    # 01.2026 (dziesiętnie: (rok-2013)*100 + miesiąc)
            105: 9410,    # nr 94, HW 10
            26:  0x2014,  # uśrednianie 2 (bity 12..15), stała czasu 1 (bity 4..7)
            18:  0x0021,  # auto_gain=1 (bit 0), Pt1000 włączony (bit 5)
            19:  0x0000,
            118: 20, 198: 20, 278: 20,          # regulacje ręczne (młodszy bajt)
            376: 0x4012, 377: 0x2600,           # regulacje automatyczne
            21:  0x5555, 23: 0, 24: 0, 25: 0,
            58:  0,       # czas BD
            97:  1112,    # hasło serwisowe
        }
        # Widok "zablokowany" (bez 0xABCD w rej. 24): wartości bieżące, np. temperatury
        self.locked = {0: 0, 1: 0}

        def put(bank, reg, val):
            hi, lo = struct.unpack(">HH", struct.pack(">f", val))
            bank[reg], bank[reg + 1] = lo, hi

        for reg, val in ((74, 1.0), (106, 0.0002), (60, 10.2), (36, 0.0),
                         (66, 0.0038), (68, -0.0252), (70, 0.0055), (76, -4.763), (78, 25.0)):
            put(self.registers, reg, val)
        for reg, val in ((57, 21.98), (59, 22.0), (61, 21.98)):
            put(self.locked, reg, val)

    def _bank(self, address):
        unlocked = self.registers.get(24) == 0xABCD
        return self.locked if (not unlocked and address in self.locked) else self.registers

    def connect(self):
        return True

    def close(self):
        pass

    def read_holding_registers(self, address: int, count: int, device_id: int = 1):
        class Result:
            def __init__(self, regs):
                self.registers = regs
            def isError(self):
                return False

        regs = [self._bank(address + i).get(address + i, 0) for i in range(count)]
        return Result(regs)

    def write_register(self, address: int, value: int, device_id: int = 1):
        class Result:
            def isError(self):
                return False

        self._bank(address)[address] = value & 0xFFFF
        if address == 25 and value == 0xEF12:
            self.registers[21] = 0x5555  # Potwierdzenie zapisu EEPROM
        return Result()

    def write_registers(self, address: int, values: list, device_id: int = 1):
        class Result:
            def isError(self):
                return False

        for i, val in enumerate(values):
            self._bank(address + i)[address + i] = val & 0xFFFF
        return Result()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Flow Meter App")
        self.resize(1050, 750)

        self.client = None
        self.modbus_thread = None
        self.worker = None

        self._init_ui()

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # 1. Pasek połączenia portu COM
        conn_bar = QFrame()
        conn_bar.setStyleSheet("background-color: #1e293b; border-radius: 6px; padding: 6px;")
        conn_layout = QHBoxLayout(conn_bar)

        conn_layout.addWidget(QLabel("<b style='color: white;'>Port COM:</b>"))
        self.combo_ports = QComboBox()
        self.combo_ports.setMinimumWidth(150)
        conn_layout.addWidget(self.combo_ports)

        self.combo_baud = QComboBox()
        self.combo_baud.addItems(["4800", "9600", "19200", "38400", "57600", "115200"])
        self.combo_baud.setCurrentText("4800")
        conn_layout.addWidget(QLabel("<b style='color: white;'>Prędkość:</b>"))
        conn_layout.addWidget(self.combo_baud)

        self.btn_refresh_ports = QPushButton("Odśwież")
        self.btn_refresh_ports.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold;")
        conn_layout.addWidget(self.btn_refresh_ports)

        self.btn_connect = QPushButton("Połącz")
        self.btn_connect.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold;")
        conn_layout.addWidget(self.btn_connect)

        self.btn_disconnect = QPushButton("Rozłącz")
        self.btn_disconnect.setStyleSheet("background-color: #dc2626; color: white; font-weight: bold;")
        self.btn_disconnect.setEnabled(False)
        conn_layout.addWidget(self.btn_disconnect)

        self.lbl_status = QLabel("<span style='color: #94a3b8;'>Status: Rozłączony</span>")
        conn_layout.addSpacing(20)
        conn_layout.addWidget(self.lbl_status)
        conn_layout.addStretch()

        main_layout.addWidget(conn_bar)

        # 2. Kontener zakładek (QTabWidget)
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # 3. Zdarzenia przycisków paska
        self.btn_refresh_ports.clicked.connect(self._refresh_com_ports)
        self.btn_connect.clicked.connect(self._connect_device)
        self.btn_disconnect.clicked.connect(self._disconnect_device)

        self._refresh_com_ports()

    def _refresh_com_ports(self):
        self.combo_ports.clear()
        #self.combo_ports.addItem("SYMULATOR (Brak kabla)", "DUMMY")
        ports = serial.tools.list_ports.comports()
        for p in ports:
            self.combo_ports.addItem(f"{p.device} ({p.description})", p.device)


    def _connect_device(self):
        """Nawiązanie połączenia z wybranym portem COM i uruchomienie wątku ModbusWorker"""
        selected_port = self.combo_ports.currentData()

        if selected_port == "DUMMY":
            self.client = DummyModbusClient()
            self.client.connect()
            self.lbl_status.setText("<span style='color: #38bdf8;'>Status: Połączono (SYMULATOR)</span>")
        else:
            baud = int(self.combo_baud.currentText())
            self.client = ModbusSerialClient(
                port=selected_port,
                baudrate=baud,
                bytesize=8,
                parity="N",
                stopbits=1,
                timeout=1.0
            )
            if not self.client.connect():
                QMessageBox.critical(self, "Błąd", f"Nie można otworzyć portu {selected_port}!")
                self.client = None
                return
            self.lbl_status.setText(f"<span style='color: #4ade80;'>Status: Połączono ({selected_port})</span>")

        self.device_handle = DeviceHandle(get_client_fn=lambda: self.client)

        # Wczytanie definicji JSON
        json_path = os.path.join(os.path.dirname(__file__), "config", "config_service.json")
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                groups = json.load(f)
            param_defs = {p["key"]: p for g in groups for p in g.get("params", [])}
        except Exception as e:
            QMessageBox.critical(self, "Błąd JSON", f"Nie można wczytać pliku {json_path}:\n{e}")
            return

        # 3. Utworzenie wątku i pracownika ModbusWorker
        self.modbus_thread = QThread()
        self.worker = ModbusWorker(
            device_handle=self.device_handle,
            param_definitions=param_defs,
            slave_id=1
        )
        self.worker.moveToThread(self.modbus_thread)

        # 4. Utworzenie widoku ServiceTab i wpięcie do zakładek
        self.service_tab = ServiceTab(config_path=json_path)
        self.tabs.clear()
        self.tabs.addTab(self.service_tab, "Serwis (Arkusz S)")

        # 5. ŁĄCZENIE SYGNAŁÓW (WIDOK <---> WORKER)
        # A. Żądania z widoku do wątku wykonawczego:
        self.service_tab.request_param_read.connect(self.worker.read_parameter)
        self.service_tab.request_param_write.connect(self.worker.write_parameter)
        self.service_tab.request_group_read.connect(self.worker.read_group)
        self.service_tab.request_group_write.connect(self.worker.write_group)
        self.service_tab.request_all_read.connect(self.worker.read_all)
        self.service_tab.request_all_write.connect(self.worker.write_all)

        # B. Odpowiedzi z wątku wykonawczego do widoku:
        self.worker.param_read_done.connect(self.service_tab.on_param_read_done)
        self.worker.param_write_done.connect(self.service_tab.on_param_write_done)
        self.worker.group_read_done.connect(self.service_tab.on_group_read_done)
        self.worker.group_write_done.connect(self.service_tab.on_group_write_done)
        self.worker.all_read_done.connect(self.service_tab.on_all_read_done)
        self.worker.all_write_done.connect(self.service_tab.on_all_write_done)

        # D. Akcje i procedury:
        self.service_tab.request_operation.connect(self.worker.run_operation)
        self.worker.op_progress.connect(self.service_tab.on_op_progress)
        self.worker.op_finished.connect(self.service_tab.on_op_finished)
        # przerwanie: wywołanie BEZPOŚREDNIE (worker jest zajęty, sygnał by czekał)
        self.service_tab.set_cancel_handler(self.worker.request_cancel)

        # C. Blokada interfejsu na czas trwania zapytania i obsługa błędów:
        self.worker.busy_changed.connect(self.service_tab.set_busy_state)
        self.worker.error_occurred.connect(self._show_modbus_error)

        # Start pętli zdarzeń w wątku
        self.modbus_thread.start()

        self.btn_connect.setEnabled(False)
        self.btn_disconnect.setEnabled(True)
        self.combo_ports.setEnabled(False)

        # Automatyczny odczyt po połączeniu
        self.service_tab.request_all_read.emit()

    def _disconnect_device(self):
        if self.modbus_thread and self.modbus_thread.isRunning():
            self.modbus_thread.quit()
            self.modbus_thread.wait()

        if self.client:
            self.client.close()
            self.client = None

        self.tabs.clear()
        self.btn_connect.setEnabled(True)
        self.btn_disconnect.setEnabled(False)
        self.combo_ports.setEnabled(True)
        self.lbl_status.setText("<span style='color: #94a3b8;'>Status: Rozłączony</span>")

    def _show_modbus_error(self, message: str):
        QMessageBox.critical(self, "Błąd Magistrali Modbus", message)

    def closeEvent(self, event):
        """Bezpieczne zatrzymanie wątku przed zamknięciem okna."""
        if self.modbus_thread and self.modbus_thread.isRunning():
            self.modbus_thread.quit()
            self.modbus_thread.wait()
        if self.client:
            self.client.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()
    sys.exit(app.exec())