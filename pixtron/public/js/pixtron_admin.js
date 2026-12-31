/* Pixtron Admin Console — Shell, Theme Toggle & API Helpers */
window.PixtronAdmin = (function () {
	"use strict";

	function esc(v) {
		if (v === null || v === undefined) return "";
		return String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
	}

	function money(v) {
		return "₹" + Number(v || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
	}

	let toastTimer = null;
	function toast(msg) {
		const el = document.getElementById("paToast");
		if (!el) return;
		el.textContent = msg;
		el.classList.add("show");
		clearTimeout(toastTimer);
		toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2600);
	}

	function call(method, args) {
		return new Promise(function (resolve, reject) {
			if (!window.frappe || typeof frappe.call !== "function") {
				return reject(new Error("Frappe client unavailable"));
			}
			frappe.call({
				method: method,
				args: args || {},
				callback: function (r) { resolve(r.message); },
				error: function (e) { reject(e); },
			});
		});
	}

	function badge(label, color) {
		const cls = color || "grey";
		return '<span class="pa-badge pa-badge-' + cls + '">' + esc(label || "Unknown") + "</span>";
	}

	function init() {
		const app = document.getElementById("paApp");
		const sidebar = document.getElementById("paSidebar");
		const backdrop = document.getElementById("paBackdrop");
		const menuBtn = document.getElementById("paMenuBtn");
		const collapseBtn = document.getElementById("paCollapseBtn");
		const themeBtn = document.getElementById("paThemeBtn");

		if (app) {
			try {
				const saved = localStorage.getItem("pa_theme");
				if (saved === "dark" || saved === "light") app.setAttribute("data-theme", saved);
				if (themeBtn) themeBtn.textContent = app.getAttribute("data-theme") === "dark" ? "Light" : "Dark";
				if (window.innerWidth >= 1024 && localStorage.getItem("pa_collapsed") === "1") {
					app.classList.add("collapsed");
				}
			} catch (e) {}
		}

		if (themeBtn && app) {
			themeBtn.addEventListener("click", function () {
				const next = app.getAttribute("data-theme") === "dark" ? "light" : "dark";
				app.setAttribute("data-theme", next);
				themeBtn.textContent = next === "dark" ? "Light" : "Dark";
				try { localStorage.setItem("pa_theme", next); } catch (e) {}
			});
		}

		if (collapseBtn && app) {
			collapseBtn.addEventListener("click", function () {
				const c = app.classList.toggle("collapsed");
				try { localStorage.setItem("pa_collapsed", c ? "1" : "0"); } catch (e) {}
			});
		}

		if (menuBtn && sidebar && backdrop) {
			menuBtn.addEventListener("click", function () {
				const open = sidebar.classList.toggle("open");
				backdrop.classList.toggle("open", open);
			});
			backdrop.addEventListener("click", function () {
				sidebar.classList.remove("open");
				backdrop.classList.remove("open");
			});
		}

		document.addEventListener("keydown", function (e) {
			if (e.key === "Escape") {
				if (sidebar) sidebar.classList.remove("open");
				if (backdrop) backdrop.classList.remove("open");
				document.querySelectorAll(".pa-modal-bg.open").forEach(function (m) { m.classList.remove("open"); });
			}
		});
	}

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", init);
	} else {
		init();
	}

	return { esc: esc, money: money, toast: toast, call: call, badge: badge };
})();
