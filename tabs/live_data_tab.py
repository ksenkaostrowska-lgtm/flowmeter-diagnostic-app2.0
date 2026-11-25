"""
Pomiary na żywo w zakładce "Live Data" odświeżane w tle w osobnym wątku.
"""

import threading
import time

import customtkinter as ctk

from communication.live_data_tab_handle import LiveDataHandle


class TemperaturesSection(ctk.CTkFrame):

	def __init__(self, master):
		super().__init__(master)

		lbl_title = ctk.CTkLabel(
			self,
			text="Temperatury Ścieżek Pomiarowych",
			font=("Arial", 14, "bold"),
		)
		lbl_title.pack(pady=5)

		self._lbl_temp_ab = ctk.CTkLabel(
			self, text="Ścieżka AB (Rej 57): --- °C", font=("Arial", 13)
		)
		self._lbl_temp_ab.pack(pady=2)

		self._lbl_temp_cd = ctk.CTkLabel(
			self, text="Ścieżka CD (Rej 59): --- °C", font=("Arial", 13)
		)
		self._lbl_temp_cd.pack(pady=2)

		self._lbl_temp_ef = ctk.CTkLabel(
			self, text="Ścieżka EF (Rej 61): --- °C", font=("Arial", 13)
		)
		self._lbl_temp_ef.pack(pady=2)

	def update_temperatures(self, temp_ab: float, temp_cd: float, temp_ef: float):
		self._lbl_temp_ab.configure(text=f"Ścieżka AB (Rej 57): {temp_ab:.2f} °C")
		self._lbl_temp_cd.configure(text=f"Ścieżka CD (Rej 59): {temp_cd:.2f} °C")
		self._lbl_temp_ef.configure(text=f"Ścieżka EF (Rej 61): {temp_ef:.2f} °C")


class PressureSection(ctk.CTkFrame):

	def __init__(self, master):
		super().__init__(master)

		lbl_title = ctk.CTkLabel(
			self,
			text="Ciśnienie w Układzie",
			font=("Arial", 14, "bold"),
		)
		lbl_title.pack(pady=5)

		self._lbl_pressure = ctk.CTkLabel(
			self,
			text="Ciśnienie ogólne (Rej 2): --- bar",
			font=("Arial", 13, "bold"),
			text_color="#3B8ED0",
		)
		self._lbl_pressure.pack(pady=4)

	def update_pressure(self, press_val: float):
		self._lbl_pressure.configure(
			text=f"Ciśnienie ogólne (Rej 2): {press_val:.2f} bar"
		)


class LiveDataTab(ctk.CTkFrame):
	"""Zakładka pomiarów na żywo z obsługą cyklicznego odpytywania w tle."""

	def __init__(self, master, handle: LiveDataHandle):
		super().__init__(master, fg_color="transparent")
		self._handle = handle

		self._stop_event = threading.Event()
		self._polling_thread = None

		self.temps_section = TemperaturesSection(self)
		self.temps_section.pack(pady=10, padx=10, fill="x")

		self.pressure_section = PressureSection(self)
		self.pressure_section.pack(pady=10, padx=10, fill="x")

		# Panel sterowania odświeżaniem
		f_ctrl = ctk.CTkFrame(self, fg_color="transparent")
		f_ctrl.pack(pady=10)

		self._btn_toggle = ctk.CTkButton(
			f_ctrl,
			text="Uruchom pomiary na żywo",
			command=self._on_toggle_polling,
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			width=220,
		)
		self._btn_toggle.pack(side="left", padx=5)

		self._lbl_status = ctk.CTkLabel(
			self,
			text="Status: Zatrzymano odpytywanie",
			font=("Arial", 11, "italic"),
			text_color="gray",
		)
		self._lbl_status.pack(pady=4)

	def _on_toggle_polling(self):
		if self._polling_thread and self._polling_thread.is_alive():
			self.stop_polling()
		else:
			self.start_polling()

	def start_polling(self):
		"""Uruchamia czytanie pomiarów"""
		self._stop_event.clear()
		self._btn_toggle.configure(
			text="Zatrzymaj pomiary",
			fg_color="#D32F2F",
			hover_color="#9A0007",
		)
		self._lbl_status.configure(
			text="Status: Trwa ciągły odczyt pomiarów...",
			text_color="#2E7D32",
		)

		self._polling_thread = threading.Thread(
			target=self._worker_loop, daemon=True
		)
		self._polling_thread.start()

	def stop_polling(self):
		"""zatrzymanie pętli odpytywania"""
		self._stop_event.set()
		self._btn_toggle.configure(
			text="Uruchom pomiary na żywo",
			fg_color="#2E7D32",
			hover_color="#1B5E20",
		)
		self._lbl_status.configure(
			text="Status: Zatrzymano odpytywanie",
			text_color="gray")

	def _worker_loop(self):
		"""Pętla wykonująca się w osobnym wątku."""
		while not self._stop_event.is_set():
			try:
				data = self._handle.read_measurements()
				self.after(0, self._apply_measurements, data)
			except Exception as exc:
				self.after(
					0,
					lambda e=str(exc): self._lbl_status.configure(
						text=f"Błąd odczytu: {e}", text_color="#D32F2F")
				)

			self._stop_event.wait(timeout=1.0)

	def _apply_measurements(self, data: dict):
		self.pressure_section.update_pressure(data["pressure"])
		self.temps_section.update_temperatures(
			data["temp_ab"], data["temp_cd"], data["temp_ef"])
		