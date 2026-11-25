"""
tabs/parameters_tab.py - Widok parametrów fizycznych płynu i współczynników K (Arkusz P).
W pełni modułowy komponent GUI zintegrowany z ParametersHandle.
"""

import threading
import customtkinter as ctk
from communication.parameters_tab_handle import ParametersHandle


class FluidParametersSection(ctk.CTkFrame):

	def __init__(self, master):
		super().__init__(master)

		lbl_title = ctk.CTkLabel(
			self,
			text="Parametry Fizyczne Płynu",
			font=("Arial", 14, "bold"),
		)
		lbl_title.pack(pady=5)

		f_visc = ctk.CTkFrame(self, fg_color="transparent")
		f_visc.pack(pady=5)
		ctk.CTkLabel(f_visc, text="Lepkość cieczy [mPa·s] (Rej 36):").pack(
			side="left", padx=5
		)
		self.entry_viscosity = ctk.CTkEntry(f_visc, width=100)
		self.entry_viscosity.pack(side="left", padx=5)

		f_dens = ctk.CTkFrame(self, fg_color="transparent")
		f_dens.pack(pady=5)
		ctk.CTkLabel(f_dens, text="Gęstość cieczy [kg/m³] (Rej 38):").pack(
			side="left", padx=5
		)
		self.entry_density = ctk.CTkEntry(f_dens, width=100)
		self.entry_density.pack(side="left", padx=5)

	def set_values(self, viscosity: float, density: float):
		self.entry_viscosity.delete(0, "end")
		self.entry_viscosity.insert(0, f"{viscosity:.4f}")
		self.entry_density.delete(0, "end")
		self.entry_density.insert(0, f"{density:.2f}")

	def get_values(self) -> dict:
		return {
			"viscosity": float(self.entry_viscosity.get().strip().replace(",", ".")),
			"density": float(self.entry_density.get().strip().replace(",", ".")),
		}


class CorrectionCoefficientsSection(ctk.CTkFrame):

	def __init__(self, master):
		super().__init__(master)

		lbl_title = ctk.CTkLabel(
			self,
			text="Współczynniki Korekcyjne Torów (K)",
			font=("Arial", 14, "bold"),
		)
		lbl_title.pack(pady=5)

		f_kab = ctk.CTkFrame(self, fg_color="transparent")
		f_kab.pack(pady=3)
		ctk.CTkLabel(f_kab, text="Współczynnik K_AB (Rej 156):").pack(
			side="left", padx=5
		)
		self.entry_k_ab = ctk.CTkEntry(f_kab, width=100)
		self.entry_k_ab.pack(side="left", padx=5)

		f_kcd = ctk.CTkFrame(self, fg_color="transparent")
		f_kcd.pack(pady=3)
		ctk.CTkLabel(f_kcd, text="Współczynnik K_CD (Rej 236):").pack(
			side="left", padx=5
		)
		self.entry_k_cd = ctk.CTkEntry(f_kcd, width=100)
		self.entry_k_cd.pack(side="left", padx=5)

		f_kef = ctk.CTkFrame(self, fg_color="transparent")
		f_kef.pack(pady=3)
		ctk.CTkLabel(f_kef, text="Współczynnik K_EF (Rej 316):").pack(
			side="left", padx=5
		)
		self.entry_k_ef = ctk.CTkEntry(f_kef, width=100)
		self.entry_k_ef.pack(side="left", padx=5)

	def set_values(self, k_ab: float, k_cd: float, k_ef: float):
		self.entry_k_ab.delete(0, "end")
		self.entry_k_ab.insert(0, f"{k_ab:.4f}")
		self.entry_k_cd.delete(0, "end")
		self.entry_k_cd.insert(0, f"{k_cd:.4f}")
		self.entry_k_ef.delete(0, "end")
		self.entry_k_ef.insert(0, f"{k_ef:.4f}")

	def get_values(self) -> dict:
		return {
			"k_ab": float(self.entry_k_ab.get().strip().replace(",", ".")),
			"k_cd": float(self.entry_k_cd.get().strip().replace(",", ".")),
			"k_ef": float(self.entry_k_ef.get().strip().replace(",", ".")),
		}


class ParametersTab(ctk.CTkFrame):

	def __init__(self, master, handle: ParametersHandle):
		super().__init__(master, fg_color="transparent")
		self._handle = handle

		self.fluid_section = FluidParametersSection(self)
		self.fluid_section.pack(pady=10, padx=10, fill="x")

		self.k_section = CorrectionCoefficientsSection(self)
		self.k_section.pack(pady=10, padx=10, fill="x")

		frame_actions = ctk.CTkFrame(self, fg_color="transparent")
		frame_actions.pack(pady=15)

		self._btn_read = ctk.CTkButton(
			frame_actions,
			text="Odczytaj z urządzenia",
			command=self._on_read_click,
			width=180,
		)
		self._btn_read.pack(side="left", padx=10)

		self._btn_write = ctk.CTkButton(
			frame_actions,
			text="Zapisz do urządzenia (0xABCD)",
			command=self._on_write_click,
			fg_color="#2E7D32",
			hover_color="#1B5E20",
			width=220,
		)
		self._btn_write.pack(side="left", padx=10)

		self._lbl_status = ctk.CTkLabel(
			self,
			text="Status: Gotowy",
			font=("Arial", 12, "italic"),
			text_color="gray",
		)
		self._lbl_status.pack(pady=5)

	def update_status(self, text: str, color: str = "gray"):
		self._lbl_status.configure(text=f"Status: {text}", text_color=color)

	# --- ODCZYT ---
	def _on_read_click(self):
		self.update_status("Odczytywanie parametrów z urządzenia...", "#3B8ED0")
		self._btn_read.configure(state="disabled")
		threading.Thread(target=self._worker_read, daemon=True).start()

	def _worker_read(self):
		try:
			data = self._handle.read_all()
			self.after(0, lambda: self._apply_read_data(data))
		except Exception as exc:
			self.after(0, lambda err = str(exc): self.update_status(f"Błąd odczytu: {err}", "#D32F2F"))
		finally:
			self.after(0, lambda: self._btn_read.configure(state="normal"))

	def _apply_read_data(self, d: dict):
		self.fluid_section.set_values(d["viscosity"], d["density"])
		self.k_section.set_values(d["k_ab"], d["k_cd"], d["k_ef"])
		self.update_status("Odczytano pomyślnie!", "#2E7D32")

	# --- ZAPIS ---
	def _on_write_click(self):
		try:
			params = {}
			params.update(self.fluid_section.get_values())
			params.update(self.k_section.get_values())
		except ValueError:
			self.update_status("Błąd: Wprowadzono niepoprawne liczby!", "#D32F2F")
			return

		self.update_status("Zapisywanie i utrwalanie w EEPROM...", "#F57C00")
		self._btn_write.configure(state="disabled")
		threading.Thread(target=self._worker_write, args=(params,), daemon=True).start()

	def _worker_write(self, params: dict):
		try:
			self._handle.write_all(params)
			self.after(0, lambda: self.update_status("Pomyślnie zapisano w EEPROM!", "#2E7D32"))
		except Exception as exc:
			self.after(0, lambda err = str(exc): self.update_status(f"Błąd zapisu: {err}", "#D32F2F"))
		finally:
			self.after(0, lambda: self._btn_write.configure(state="normal"))