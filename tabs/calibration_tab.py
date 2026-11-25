"""
tabs/calibration_tab.py - Pełny widok zakładki kalibracji i wzorcowania.
Zawiera sekcję automatycznego zerowania torów oraz wzorcowania wagowego (Arkusz P).
"""

import threading
import customtkinter as ctk
from calculations import calculate_mass_calibration


class ZeroCalibrationSection(ctk.CTkFrame):
	"""Sekcja kalibracji zerowej (Brak przepływu w rurociągu)."""

	def __init__(self, master, handle: CalibrationHandle):
		super().__init__(master)
		self._handle = handle

		lbl_title = ctk.CTkLabel(
			self,
			text="1. Procedura Automatycznego Zerowania (Brak przepływu)",
			font=("Arial", 13, "bold"),
		)
		lbl_title.pack(pady=5, anchor="w", padx=10)

		frame_inputs = ctk.CTkFrame(self, fg_color="transparent")
		frame_inputs.pack(fill="x", padx=10, pady=5)

		ctk.CTkLabel(frame_inputs, text="Czas zerowania [s]:").pack(side="left", padx=5)
		self._entry_zero_time = ctk.CTkEntry(frame_inputs, width=70)
		self._entry_zero_time.insert(0, "10")
		self._entry_zero_time.pack(side="left", padx=5)

		self._btn_start_zero = ctk.CTkButton(
			frame_inputs,
			text="Uruchom Zerowanie (Rej 21)",
			command=self._on_start_zero,
			fg_color="#D32F2F",
			hover_color="#9A0007",
			width=180
		)
		self._btn_start_zero.pack(side="left", padx=15)

		self._lbl_zero_results = ctk.CTkLabel(
			self,
			text="Wyniki zera: AB (Rej 122): --- | CD (Rej 202): --- | EF (Rej 282): ---",
			font=("Arial", 11)
		)
		self._lbl_zero_results.pack(pady=(0, 5), padx=10, anchor="w")

	def _on_start_zero(self):
		try:
			duration = int(self._entry_zero_time.get().strip())
			if duration <= 0:
				raise ValueError("Czas musi być większy od zera")
		except ValueError as err:
			self._lbl_zero_results.configure(
				text=f"Błąd: {err}", text_color="#D32F2F"
			)
			return

		self._btn_start_zero.configure(state="disabled")
		self._lbl_zero_results.configure(
			text=f"Trwa zerowanie przetwornika ({duration} s)...",
			text_color="#3B8ED0",
		)
		threading.Thread(
			target=self._worker_zero, args=(duration,), daemon=True).start()

	def _worker_zero(self, duration: int):
		try:
			res = self._handle.run_zero_calibration(duration_s=duration)
			self.after(
				0,
				lambda: self.update_results(
					res["zero_ab"], res["zero_cd"], res["zero_ef"]
				),
			)
		except Exception as exc:
			self.after(
				0,
				lambda err = str(exc): self._lbl_zero_results.configure(
					text=f"Błąd zerowania: {err}", text_color="#D32F2F"
				))
		finally:
			self.after(0, lambda: self._btn_start_zero.configure(state="normal"))

	def update_results(self, z_ab: float, z_cd: float, z_ef: float):
		self._lbl_zero_results.configure(
			text=f"Wyniki zera: AB: {z_ab:.6f} | CD: {z_cd:.6f} | EF: {z_ef:.6f}",
			text_color="#2E7D32",
		)


class MassCalibrationSection(ctk.CTkFrame):
	"""Sekcja wzorcowania na zbiorniku wagowym i korekcji współczynnika K."""

	def __init__(self, master, handle: CalibrationHandle):
		super().__init__(master)
		self._handle = handle
		self._calculated_k_target = None

		lbl_title = ctk.CTkLabel(
			self,
			text="2. Wzorcowanie na Zbiorniku Wagowym (Wyznaczenie K)",
			font=("Arial", 13, "bold"),
		)
		lbl_title.pack(pady=5, anchor="w", padx=10)

		# Formularz wejściowy
		f_in = ctk.CTkFrame(self, fg_color="transparent")
		f_in.pack(fill="x", padx=10, pady=2)

		ctk.CTkLabel(f_in, text="Masa [kg]:").grid(
			row=0, column=0, padx=5, pady=2, sticky="w"
		)
		self.ent_mass = ctk.CTkEntry(f_in, width=80)
		self.ent_mass.insert(0, "500.00")
		self.ent_mass.grid(row=0, column=1, padx=5, pady=2)

		ctk.CTkLabel(f_in, text="Czas [s]:").grid(
			row=0, column=2, padx=5, pady=2, sticky="w"
		)
		self.ent_time = ctk.CTkEntry(f_in, width=80)
		self.ent_time.insert(0, "60.0")
		self.ent_time.grid(row=0, column=3, padx=5, pady=2)

		ctk.CTkLabel(f_in, text="Temp [°C]:").grid(
			row=0, column=4, padx=5, pady=2, sticky="w"
		)
		self.ent_temp = ctk.CTkEntry(f_in, width=80)
		self.ent_temp.insert(0, "20.0")
		self.ent_temp.grid(row=0, column=5, padx=5, pady=2)

		ctk.CTkLabel(f_in, text="Obj. miernika [dm³]:").grid(
			row=1, column=0, padx=5, pady=4, sticky="w"
		)
		self.ent_meter_vol = ctk.CTkEntry(f_in, width=80)
		self.ent_meter_vol.insert(0, "505.20")
		self.ent_meter_vol.grid(row=1, column=1, padx=5, pady=4)

		ctk.CTkLabel(f_in, text="Aktualny K (JEST):").grid(
			row=1, column=2, padx=5, pady=4, sticky="w"
		)
		self.ent_k_current = ctk.CTkEntry(f_in, width=80)
		self.ent_k_current.insert(0, "1.0000")
		self.ent_k_current.grid(row=1, column=3, padx=5, pady=4)

		ctk.CTkLabel(f_in, text="Docelowy tor:").grid(
			row=1, column=4, padx=5, pady=4, sticky="w"
		)
		self.cmb_track = ctk.CTkComboBox(
			f_in,
			values=["Tor AB (Rej 156)", "Tor CD (Rej 236)", "Tor EF (Rej 316)"],
			width=150,
		)
		self.cmb_track.set("Tor AB (Rej 156)")
		self.cmb_track.grid(row=1, column=5, padx=5, pady=4)

		# Ramka prezentacji wyników
		f_res = ctk.CTkFrame(self, fg_color="transparent")
		f_res.pack(fill="x", padx=10, pady=4)

		self._lbl_vol_ref = ctk.CTkLabel(f_res, text="Objętość wzorzec: --- dm³")
		self._lbl_vol_ref.grid(row=0, column=0, padx=5, pady=2, sticky="w")

		self._lbl_error = ctk.CTkLabel(
			f_res,
			text="Błąd względny: --- %",
			font=("Arial", 12, "bold"),
			text_color="#3B8ED0",
		)
		self._lbl_error.grid(row=0, column=1, padx=20, pady=2, sticky="w")

		self._lbl_k_target = ctk.CTkLabel(
			f_res,
			text="Nowy K (MA BYĆ): ---",
			font=("Arial", 12, "bold"),
			text_color="#2E7D32",
		)
		self._lbl_k_target.grid(row=0, column=2, padx=10, pady=2, sticky="w")

		# Przyciski operacyjne
		f_btn = ctk.CTkFrame(self, fg_color="transparent")
		f_btn.pack(fill="x", padx=10, pady=6)

		ctk.CTkButton(
			f_btn,
			text="Przelicz błąd i nowy K",
			command=self._on_calculate,
			width=160,
		).pack(side="left", padx=5)

		self._btn_apply = ctk.CTkButton(
			f_btn,
			text="Wpisz nowy K do urządzenia",
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			command=self._on_apply,
			width=180,
		)
		self._btn_apply.pack(side="left", padx=5)

		self._lbl_status = ctk.CTkLabel(
			self,
			text="Status: Gotowy",
			font=("Arial", 11, "italic"),
			text_color="gray",
		)
		self._lbl_status.pack(pady=(0, 5), padx=10, anchor="w")

	def _on_calculate(self):
		try:
			m = float(self.ent_mass.get().strip().replace(",", "."))
			t = float(self.ent_time.get().strip().replace(",", "."))
			temp = float(self.ent_temp.get().strip().replace(",", "."))
			v_m = float(self.ent_meter_vol.get().strip().replace(",", "."))
			k_cur = float(self.ent_k_current.get().strip().replace(",", "."))

			res = calculate_mass_calibration(m, temp, t, v_m, k_cur)
			self._lbl_vol_ref.configure(
				text=f"Objętość wzorzec: {res['volume_ref_dm3']:.2f} dm³"
			)

			err = res["error_pct"]
			if abs(err) <= 0.5:
				err_color = "#2E7D32"
			elif abs(err) <= 1.5:
				err_color = "#FF9800"
			else:
				err_color = "#D32F2F"

			self._lbl_error.configure(
				text=f"Błąd: {err:+.2f} %", text_color=err_color
			)

			self._calculated_k_target = res["k_target"]
			self._lbl_k_target.configure(
				text=f"Nowy K: {self._calculated_k_target:.4f}"
			)
			self.update_status("Obliczono pomyślnie!", "#2E7D32")
		except Exception as e:
			self.update_status(f"Błąd obliczeń: {e}", "#D32F2F")

	def _on_apply(self):
		if self._calculated_k_target is None:
			self.update_status("Najpierw kliknij 'Przelicz'!", "#D32F2F")
			return

		reg_map = {
			"Tor AB (Rej 156)": 156,
			"Tor CD (Rej 236)": 236,
			"Tor EF (Rej 316)": 316,
		}
		reg_addr = reg_map.get(self.cmb_track.get(), 156)
		k_val = self._calculated_k_target

		self.update_status(
			f"Zapisywanie K ({k_val:.4f}) do Rej {reg_addr}...", "#F57C00"
		)
		self._btn_apply.configure(state="disabled")

		threading.Thread(
			target=self._worker_write_k, args=(reg_addr, k_val), daemon=True
		).start()

	def _worker_write_k(self, reg_addr: int, k_val: float):
		try:
			self._handle.write_single_k(reg_addr=reg_addr, k_value=k_val)
			self.after(
				0,
				lambda: self.update_status(
					f"Pomyślnie zapisano nowy K ({k_val:.4f}) w EEPROM!",
					"#2E7D32",
				),
			)
		except Exception as exc:
			self.after(0, lambda err = str(exc): self.update_status(f"Błąd zapisu K: {err}", "#D32F2F"))
		finally:
			self.after(0, lambda: self._btn_apply.configure(state="normal"))

	def update_status(self, text: str, color: str = "gray"):
		self._lbl_status.configure(text=f"Status: {text}", text_color=color)


class CalibrationTab(ctk.CTkFrame):
	"""Zakładka pełnej kalibracji: Zerowanie + Wzorcowanie Wagowe."""

	def __init__(self, master, handle: CalibrationHandle):
		super().__init__(master, fg_color="transparent")
		self._handle = handle

		self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
		self.scroll.pack(fill="both", expand=True, padx=5, pady=5)

		# 1. Sekcja zerowania
		self.zero_section = ZeroCalibrationSection(self.scroll, handle=self._handle)
		self.zero_section.pack(pady=8, padx=10, fill="x")

		# 2. Sekcja wagowa
		self.mass_section = MassCalibrationSection(self.scroll, handle=self._handle)
		self.mass_section.pack(pady=8, padx=10, fill="x")

	def update_results(self, z_ab: float, z_cd: float, z_ef: float):
		self.zero_section.update_results(z_ab, z_cd, z_ef)