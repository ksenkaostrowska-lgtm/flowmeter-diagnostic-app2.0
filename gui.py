"""
main.py - Główny punkt wejścia aplikacji SCADA (PySide6).
Zarządza oknem głównym, połączeniem szeregowym RS485 (Modbus RTU)
oraz montażem zakładek z wstrzykiwaniem uchwytów komunikacyjnych.
"""

import sys
import json
import serial.tools.list_ports
from pymodbus.client import ModbusSerialClient

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QPushButton, QLabel, QComboBox, QMessageBox, QFrame
)

# Warstwa GUI i komunikacji
from tabs.service_tab import ServiceTab
from tabs.user_tab import UserTab
from tabs.viscosity_tab import ViscosityTab
from tabs.pipe_tab import PipeTab

TAB_CLASSES = [ServiceTab, UserTab, ViscosityTab, PipeTab]  # Kolejność zakładek w GUI
from communication.ModbusWorker import ModbusWorker
from communication.DeviceHandle import DeviceHandle


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Flow Meter Configurator")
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

        conn_layout.addWidget(QLabel("<b style='color: white;'>Baud rate:</b>"))
        self.combo_baud = QComboBox()
        self.combo_baud.setMinimumWidth(70)
        for baud in (1200, 2400, 4800, 9600):
            self.combo_baud.addItem(str(baud), baud)
        self.combo_baud.setCurrentText("4800")
        conn_layout.addWidget(self.combo_baud)

        self.btn_refresh_ports = QPushButton("Odśwież")
        self.btn_refresh_ports.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold;")
        conn_layout.addWidget(self.btn_refresh_ports)

        self.btn_connect = QPushButton("Połącz")
        self.btn_connect.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold;")
        conn_layout.addWidget(self.btn_connect)

        self.btn_disconnect = QPushButton("Rozłącz")
        self.btn_disconnect.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold;")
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
        ports = serial.tools.list_ports.comports()
        for p in ports:
            self.combo_ports.addItem(f"{p.device} ({p.description})", p.device)


    # INICJALIZACJA WĄTKU I ŁĄCZENIE SYGNAŁÓW
    def _connect_device(self):
        selected_port = self.combo_ports.currentData()


        self.client = ModbusSerialClient(
            port=selected_port,
            baudrate=self.combo_baud.currentData(),
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=1.0,
            retries=1
        )
        if not self.client.connect():
            QMessageBox.critical(self, "Błąd", f"Nie można otworzyć portu {selected_port}!")
            self.client = None
            return
        self.lbl_status.setText(f"<span style='color: #4ade80;'>Status: Połączono "
                                f"({selected_port}, {self.combo_baud.currentData()} bd)</span>")

        # 2. Inicjalizacja uchwytu sprzętowego
        self.device_handle = DeviceHandle(get_client_fn=lambda: self.client)

        # Wczytanie definicji JSON wszystkich zakładek
        param_defs = {}
        for tab_cls in TAB_CLASSES:
            json_path = tab_cls.config_path()
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    groups = json.load(f)
            except Exception as e:
                QMessageBox.critical(self, "Błąd JSON", f"Nie można wczytać pliku {json_path}:\n{e}")
                return
            for p in (p for g in groups for p in g.get("params", [])):
                if p["key"] in param_defs:
                    QMessageBox.critical(self, "Błąd JSON",
                                         f"Klucz '{p['key']}' występuje w kilku plikach konfiguracji.")
                    return
                param_defs[p["key"]] = p

        # 3. Utworzenie wątku i pracownika ModbusWorker (jeden, wspólny dla zakładek)
        self.modbus_thread = QThread()
        self.worker = ModbusWorker(
            device_handle=self.device_handle,
            param_definitions=param_defs,
            slave_id=1
        )
        self.worker.moveToThread(self.modbus_thread)
        self.worker.error_occurred.connect(self._show_modbus_error)

        # 4. Zakładki - każda klasa ma własny plik JSON i tytuł
        self.tabs.clear()
        self.param_tabs = []
        for tab_cls in TAB_CLASSES:
            tab = tab_cls()
            self.tabs.addTab(tab, tab_cls.TITLE)
            self._connect_tab(tab)
            self.param_tabs.append(tab)
        self.service_tab = self.param_tabs[0]

        # Start pętli zdarzeń w wątku
        self.modbus_thread.start()

        self.btn_connect.setEnabled(False)
        self.btn_disconnect.setEnabled(True)
        self.combo_ports.setEnabled(False)
        self.combo_baud.setEnabled(False)

        # Automatyczny odczyt po połączeniu (wszystkie zakładki)
        self.service_tab.request_all_read.emit()

    def _connect_tab(self, tab):
        """Łączy sygnały zakładki z workerem. Odpowiedzi trafiają do wszystkich zakładek,
        każda bierze tylko swoje klucze."""
        # A. Żądania z widoku do wątku wykonawczego
        tab.request_param_read.connect(self.worker.read_parameter)
        tab.request_param_write.connect(self.worker.write_parameter)
        tab.request_group_read.connect(self.worker.read_group)
        tab.request_group_write.connect(self.worker.write_group)
        tab.request_all_read.connect(self.worker.read_all)
        tab.request_all_write.connect(self.worker.write_all)
        tab.request_operation.connect(self.worker.run_operation)
        # przerwanie: wywołanie BEZPOŚREDNIE (worker jest zajęty, sygnał by czekał)
        tab.set_cancel_handler(self.worker.request_cancel)

        # B. Odpowiedzi z wątku wykonawczego do widoku
        self.worker.param_read_done.connect(tab.on_param_read_done)
        self.worker.param_write_done.connect(tab.on_param_write_done)
        self.worker.group_read_done.connect(tab.on_group_read_done)
        self.worker.group_write_done.connect(tab.on_group_write_done)
        self.worker.all_read_done.connect(tab.on_all_read_done)
        self.worker.all_write_done.connect(tab.on_all_write_done)
        self.worker.op_progress.connect(tab.on_op_progress)
        self.worker.op_finished.connect(tab.on_op_finished)

        # C. Blokada interfejsu na czas trwania zapytania
        self.worker.busy_changed.connect(tab.set_busy_state)

    def closeEvent(self, event):
        """Bezpieczne zatrzymanie wątku przed zamknięciem okna."""
        self._stop_worker()
        event.accept()

    def _stop_worker(self):
        """Zatrzymuje wątek Modbus bez wieszania aplikacji, także gdy worker czeka na odpowiedź."""
        if getattr(self, "device_handle", None):
            self.device_handle.abort()      # kolejne zapytania kończą się od razu
        if self.worker:
            self.worker.request_cancel()    # przerywa procedury (czekanie, uśrednianie)
        if self.client:
            try:
                self.client.close()         # przerywa trwające czekanie na odpowiedź
            except Exception:
                pass
        if self.modbus_thread and self.modbus_thread.isRunning():
            self.modbus_thread.quit()
            if not self.modbus_thread.wait(5000):
                self.modbus_thread.terminate()  # ostateczność - wątek nie kończy się sam
                self.modbus_thread.wait(1000)
        self.client = None


    def _disconnect_device(self):
        self._stop_worker()
        self.tabs.clear()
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
        self.combo_baud.setEnabled(True)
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