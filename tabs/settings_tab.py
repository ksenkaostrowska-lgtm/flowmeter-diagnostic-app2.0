"""
tabs/settings_tab.py - Widok ustawień przetwornika, wyjść fizycznych, portu RS485 i procedur kalibracyjnych.
W pełni niezależny moduł GUI zintegrowany z SettingsHandle.
"""

import threading

import customtkinter as ctk

from calculations import LANGUAGES, LANGUAGES_REV
from communication.settings_tab_handle import SettingsHandle


class SettingsTab(ctk.CTkFrame):

	def __init__(self, master, handle: SettingsHandle):
		super().__init__(master, fg_color="transparent")
		self._handle = handle

		self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
		self.scroll.pack(fill="both", expand=True, padx=5, pady=5)

		self._create_calibration_controls()
		self._create_analog_pulse_settings()
		self._create_port_and_display_settings()
		self._create_footer_status()

	def _create_calibration_controls(self):
		grp_calib = ctk.CTkFrame(self.scroll)
		grp_calib.pack(fill="x", padx=10, pady=5)

		lbl_calib = ctk.CTkLabel(
			grp_calib,
			text="Procedury Kalibracji i Liczniki (Rejestr 19)",
			font=("Arial", 13, "bold"),
		)
		lbl_calib.grid(row=0, column=0, columnspan=3, padx=10, pady=5, sticky="w")

		# 1. Licznik objętości chwilowej
		ctk.CTkLabel(grp_calib, text="Licznik objętości chwilowej:").grid(
			row=1, column=0, padx=10, pady=4, sticky="w"
		)
		ctk.CTkButton(
			grp_calib,
			text="START (Bit 10)",
			width=110,
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			command=lambda: self._send_cmd(10, True),
		).grid(row=1, column=1, padx=5, pady=4)
		ctk.CTkButton(
			grp_calib,
			text="STOP",
			width=110,
			fg_color="#D32F2F",
			hover_color="#9A0007",
			command=lambda: self._send_cmd(10, False),
		).grid(row=1, column=2, padx=5, pady=4)

		# 2. Kalibracja wyjścia impulsowego
		ctk.CTkLabel(grp_calib, text="Kalibracja wyjścia impulsowego:").grid(
			row=2, column=0, padx=10, pady=4, sticky="w"
		)
		ctk.CTkButton(
			grp_calib,
			text="START (Bit 11)",
			width=110,
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			command=lambda: self._send_cmd(11, True),
		).grid(row=2, column=1, padx=5, pady=4)
		ctk.CTkButton(
			grp_calib,
			text="STOP",
			width=110,
			fg_color="#D32F2F",
			hover_color="#9A0007",
			command=lambda: self._send_cmd(11, False),
		).grid(row=2, column=2, padx=5, pady=4)

		# 3. Kalibracja wyjścia prądowego
		ctk.CTkLabel(grp_calib, text="Kalibracja wyjścia prądowego:").grid(
			row=3, column=0, padx=10, pady=4, sticky="w"
		)
		ctk.CTkButton(
			grp_calib,
			text="START (Bit 12)",
			width=110,
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			command=lambda: self._send_cmd(12, True),
		).grid(row=3, column=1, padx=5, pady=4)
		ctk.CTkButton(
			grp_calib,
			text="STOP",
			width=110,
			fg_color="#D32F2F",
			hover_color="#9A0007",
			command=lambda: self._send_cmd(12, False),
		).grid(row=3, column=2, padx=5, pady=4)

	def _create_analog_pulse_settings(self):
		grp_outputs = ctk.CTkFrame(self.scroll)
		grp_outputs.pack(fill="x", padx=10, pady=5)

		lbl_out = ctk.CTkLabel(
			grp_outputs,
			text="Nastawy Zakresów i Wyjść Fizycznych",
			font=("Arial", 13, "bold"),
		)
		lbl_out.grid(row=0, column=0, columnspan=4, padx=10, pady=5, sticky="w")

		ctk.CTkLabel(grp_outputs, text="Przepływ zakresowy (Rej 108):").grid(
			row=1, column=0, padx=10, pady=4, sticky="w"
		)
		self.ent_qzakr = ctk.CTkEntry(grp_outputs, width=90)
		self.ent_qzakr.insert(0, "5000")
		self.ent_qzakr.grid(row=1, column=1, padx=5, pady=4, sticky="w")

		ctk.CTkLabel(grp_outputs, text="Punkt mA (Rej 85):").grid(
			row=1, column=2, padx=10, pady=4, sticky="w"
		)
		self.cmb_current_cal = ctk.CTkComboBox(
			grp_outputs, values=["0", "4", "10", "15", "20"], width=90
		)
		self.cmb_current_cal.set("4")
		self.cmb_current_cal.grid(row=1, column=3, padx=5, pady=4, sticky="w")

		ctk.CTkLabel(grp_outputs, text="Próg górny (Rej 90):").grid(
			row=2, column=0, padx=10, pady=4, sticky="w"
		)
		self.ent_prog_gora = ctk.CTkEntry(grp_outputs, width=90)
		self.ent_prog_gora.insert(0, "4000")
		self.ent_prog_gora.grid(row=2, column=1, padx=5, pady=4, sticky="w")

		ctk.CTkLabel(grp_outputs, text="Próg dolny (Rej 92):").grid(
			row=2, column=2, padx=10, pady=4, sticky="w"
		)
		self.ent_prog_dol = ctk.CTkEntry(grp_outputs, width=90)
		self.ent_prog_dol.insert(0, "10")
		self.ent_prog_dol.grid(row=2, column=3, padx=5, pady=4, sticky="w")

	def _create_port_and_display_settings(self):
		grp_cfg = ctk.CTkFrame(self.scroll)
		grp_cfg.pack(fill="x", padx=10, pady=5)

		lbl_cfg = ctk.CTkLabel(
			grp_cfg,
			text="Port RS485, Wyświetlacz i Opcje Pracy",
			font=("Arial", 13, "bold"),
		)
		lbl_cfg.grid(row=0, column=0, columnspan=4, padx=10, pady=5, sticky="w")

		# Rej 18 opcje binarne
		self.var_4_20ma = ctk.BooleanVar(value=True)
		ctk.CTkCheckBox(
			grp_cfg, text="Wyjście 4/20 mA", variable=self.var_4_20ma
		).grid(row=1, column=0, padx=10, pady=4, sticky="w")

		self.var_backlight = ctk.BooleanVar(value=True)
		ctk.CTkCheckBox(
			grp_cfg, text="Podświetlenie LCD", variable=self.var_backlight
		).grid(row=1, column=1, padx=10, pady=4, sticky="w")

		self.var_bidirect = ctk.BooleanVar(value=False)
		ctk.CTkCheckBox(
			grp_cfg, text="Dwukierunkowy", variable=self.var_bidirect
		).grid(row=1, column=2, padx=10, pady=4, sticky="w")

		self.var_signed_tot = ctk.BooleanVar(value=False)
		ctk.CTkCheckBox(
			grp_cfg, text="Sumator ze znakiem", variable=self.var_signed_tot
		).grid(row=1, column=3, padx=10, pady=4, sticky="w")

		# Rej 89
		ctk.CTkLabel(grp_cfg, text="Baud Rate:").grid(
			row=2, column=0, padx=10, pady=4, sticky="w"
		)
		self.cmb_baud = ctk.CTkComboBox(
			grp_cfg, values=["1200", "2400", "4800", "9600"], width=90
		)
		self.cmb_baud.set("9600")
		self.cmb_baud.grid(row=2, column=1, padx=5, pady=4, sticky="w")

		ctk.CTkLabel(grp_cfg, text="Adres Modbus:").grid(
			row=2, column=2, padx=10, pady=4, sticky="w"
		)
		self.ent_address = ctk.CTkEntry(grp_cfg, width=90)
		self.ent_address.insert(0, "1")
		self.ent_address.grid(row=2, column=3, padx=5, pady=4, sticky="w")

		# Rej 86
		ctk.CTkLabel(grp_cfg, text="Język:").grid(
			row=3, column=0, padx=10, pady=4, sticky="w"
		)
		self.cmb_lang = ctk.CTkComboBox(
			grp_cfg, values=list(LANGUAGES.keys()), width=110
		)
		self.cmb_lang.set("Polski")
		self.cmb_lang.grid(row=3, column=1, padx=5, pady=4, sticky="w")

		ctk.CTkLabel(grp_cfg, text="Miejsca po przecinku:").grid(
			row=3, column=2, padx=10, pady=4, sticky="w"
		)
		self.cmb_prec_flow = ctk.CTkComboBox(
			grp_cfg, values=["0", "1", "2", "3"], width=90
		)
		self.cmb_prec_flow.set("1")
		self.cmb_prec_flow.grid(row=3, column=3, padx=5, pady=4, sticky="w")

	def _create_footer_status(self):
		btn_frame = ctk.CTkFrame(self.scroll, fg_color="transparent")
		btn_frame.pack(fill="x", padx=10, pady=10)

		self._btn_read = ctk.CTkButton(
			btn_frame,
			text="Odczytaj z urządzenia",
			command=self._on_read_all,
			width=180,
		)
		self._btn_read.pack(side="left", padx=5)

		self._btn_write = ctk.CTkButton(
			btn_frame,
			text="Zapisz do urządzenia",
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			command=self._on_write_all,
			width=180,
		)
		self._btn_write.pack(side="left", padx=5)

		self._lbl_status = ctk.CTkLabel(
			self.scroll,
			text="Status: Gotowy",
			font=("Arial", 12, "italic"),
			text_color="gray",
		)
		self._lbl_status.pack(pady=5)

	def _send_cmd(self, bit_index: int, state: bool):
		"""Wysyła polecenie zmiany bitu w osobnym wątku."""
		self.update_status(f"Wysyłanie rozkazu (Bit {bit_index} -> {state})...", "#3B8ED0")
		threading.Thread(
			target=self._worker_send_cmd, args=(bit_index, state), daemon=True
		).start()

	def _worker_send_cmd(self, bit_index: int, state: bool):
		try:
			self._handle.toggle_command_bit(bit_index, state)
			self.after(
				0,
				lambda: self.update_status(
					f"Rozkaz wykonany (Bit {bit_index} = {int(state)})", "#2E7D32"
				),
			)
		except Exception as exc:
			self.after(
				0,
				lambda err = str(exc): self.update_status(f"Błąd rozkazu: {err}", "#D32F2F"),
			)

	def _on_read_all(self):
		self.update_status("Odczytywanie konfiguracji urządzenia...", "#3B8ED0")
		self._btn_read.configure(state="disabled")
		threading.Thread(target=self._worker_read_all, daemon=True).start()

	def _worker_read_all(self):
		try:
			data = self._handle.read_all()
			self.after(0, lambda: self._apply_read_data(data))
		except Exception as exc:
			self.after(
				0,
				lambda err = str(exc): self.update_status(f"Błąd odczytu: {err}", "#D32F2F"),
			)
		finally:
			self.after(0, lambda: self._btn_read.configure(state="normal"))

	def _apply_read_data(self, d: dict):
		self.ent_qzakr.delete(0, "end")
		self.ent_qzakr.insert(0, f"{d['qzakr']:.2f}")

		self.ent_prog_gora.delete(0, "end")
		self.ent_prog_gora.insert(0, f"{d['prog_gora']:.2f}")

		self.ent_prog_dol.delete(0, "end")
		self.ent_prog_dol.insert(0, f"{d['prog_dol']:.2f}")

		self.cmb_current_cal.set(str(d["current_cal_point"]))

		self.var_4_20ma.set(d["current_4_20ma"])
		self.var_backlight.set(d["backlight"])
		self.var_bidirect.set(d["bidirectional"])
		self.var_signed_tot.set(d["totalizer_signed"])

		self.cmb_baud.set(str(d["baud_rate"]))
		self.ent_address.delete(0, "end")
		self.ent_address.insert(0, str(d["address"]))

		lang_str = LANGUAGES_REV.get(d["language"], "Polski")
		self.cmb_lang.set(lang_str)
		self.cmb_prec_flow.set(str(d["flow_precision"]))

		self.update_status("Odczytano konfigurację pomyślnie!", "#2E7D32")

	def _on_write_all(self):
		try:
			data = {
				"qzakr": float(self.ent_qzakr.get().strip().replace(",", ".")),
				"prog_gora": float(self.ent_prog_gora.get().strip().replace(",", ".")),
				"prog_dol": float(self.ent_prog_dol.get().strip().replace(",", ".")),
				"current_cal_point": int(self.cmb_current_cal.get()),
				"current_4_20ma": self.var_4_20ma.get(),
				"bidirectional": self.var_bidirect.get(),
				"backlight": self.var_backlight.get(),
				"totalizer_signed": self.var_signed_tot.get(),
				"baud_rate": int(self.cmb_baud.get()),
				"address": int(self.ent_address.get().strip()),
				"language": LANGUAGES.get(self.cmb_lang.get(), 0),
				"flow_precision": int(self.cmb_prec_flow.get()),
			}
		except ValueError:
			self.update_status(
				"Błąd: Wprowadzono niepoprawne dane!", color="#D32F2F"
			)
			return

		self.update_status("Zapisywanie nastaw do EEPROM...", "#F57C00")
		self._btn_write.configure(state="disabled")
		threading.Thread(
			target=self._worker_write_all, args=(data,), daemon=True
		).start()

	def _worker_write_all(self, data: dict):
		try:
			self._handle.write_all(data)
			self.after(
				0,
				lambda: self.update_status(
					"Pomyślnie zapisano nastawy w EEPROM!", "#2E7D32"
				),
			)
		except Exception as exc:
			self.after(
				0,
				lambda err = str(exc): self.update_status(f"Błąd zapisu: {err}", "#D32F2F"),
			)
		finally:
			self.after(0, lambda: self._btn_write.configure(state="normal"))

	def update_status(self, text: str, color: str = "gray"):
		self._lbl_status.configure(text=f"Status: {text}", text_color=color)