/* Pixtron Customer Portal — Modern UI Interactions & API Helpers */
window.PixtronPortal = (function () {
	"use strict";

	const FALLBACK_IMAGE = "/assets/pixtron/images/pixtron-tv-dark.jpg";

	function escapeHtml(value) {
		if (value === null || value === undefined) return "";
		return String(value)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function formatDate(value) {
		if (!value) return "—";
		const str = String(value).slice(0, 10);
		const parts = str.split("-");
		if (parts.length !== 3) return escapeHtml(value);
		const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
		if (isNaN(dt.getTime())) return escapeHtml(value);
		return dt.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
	}

	function badgeClass(status) {
		const s = String(status || "").toLowerCase();
		if (["active", "available", "completed", "closed", "fully completed", "under warranty"].includes(s)) return "px-badge-green";
		if (["expiring soon", "pending", "registration pending", "partially completed", "work in progress", "replacement needed"].includes(s)) return "px-badge-orange";
		if (["expired", "returned", "rejected", "cancelled", "out of warranty"].includes(s)) return "px-badge-red";
		if (["approved", "scheduled", "open", "registered", "sold"].includes(s)) return "px-badge-blue";
		return "px-badge-grey";
	}

	function renderBadge(status) {
		const label = status || "Unknown";
		return '<span class="px-badge ' + badgeClass(label) + '">' + escapeHtml(label) + "</span>";
	}

	function remainingPercent(elapsedPercent, remainingDays, durationDays) {
		if (remainingDays !== null && remainingDays !== undefined && Number(durationDays) > 0) {
			return Math.max(0, Math.min(100, Math.round((Number(remainingDays) / Number(durationDays)) * 100)));
		}
		if (remainingDays !== null && remainingDays !== undefined && Number(remainingDays) < 0) return 0;
		if ((remainingDays === null || remainingDays === undefined) && !Number(elapsedPercent)) return 0;
		return Math.max(0, Math.min(100, 100 - (Number(elapsedPercent) || 0)));
	}

	function renderProgress(elapsedPercent, color, remainingDays, durationDays) {
		const p = remainingPercent(elapsedPercent, remainingDays, durationDays);
		const c = ["green", "orange", "red", "grey"].includes(color) ? color : "grey";
		return (
			'<div class="px-progress" role="progressbar" aria-valuenow="' + p + '" aria-valuemin="0" aria-valuemax="100" aria-label="Remaining warranty coverage">' +
			'<div class="px-progress-fill ' + c + '" style="width:' + p + '%"></div></div>'
		);
	}

	function remainingText(days) {
		if (days === null || days === undefined) return "Not available";
		const d = Number(days);
		if (d < 0) return "Expired " + Math.abs(d) + "d ago";
		if (d === 0) return "Expires today";
		return d + " days left";
	}

	function renderMedia(item) {
		const src = item && item.image ? item.image : FALLBACK_IMAGE;
		const alt = item && (item.product_name || item.item_code) ? item.product_name || item.item_code : "Pixtron Smart TV";
		return '<div class="px-media"><img src="' + escapeHtml(src) + '" alt="' + escapeHtml(alt) + '" loading="lazy"></div>';
	}

	function renderCopySerial(serialNo) {
		const s = escapeHtml(serialNo || "");
		return (
			'<span class="px-serial-row">' +
			'<code class="px-serial-code">' + s + "</code>" +
			'<button type="button" class="px-icon-btn" data-copy-serial="' + s + '" aria-label="Copy serial number ' + s + '" title="Copy serial number">' +
			'<svg viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>' +
			"</button></span>"
		);
	}

	let toastTimer = null;
	function showToast(msg) {
		const el = document.getElementById("pxToast");
		if (!el) return;
		el.textContent = msg;
		el.classList.add("show");
		clearTimeout(toastTimer);
		toastTimer = setTimeout(function () {
			el.classList.remove("show");
		}, 2800);
	}

	function copyText(text, btn) {
		if (!text) return;
		const done = function () {
			if (btn) {
				btn.classList.add("copied");
				const orig = btn.innerHTML;
				btn.innerHTML = '<svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>';
				setTimeout(function () {
					btn.classList.remove("copied");
					btn.innerHTML = orig;
				}, 1800);
			}
			showToast("Serial number copied");
		};
		if (navigator.clipboard && navigator.clipboard.writeText) {
			navigator.clipboard.writeText(text).then(done).catch(function () {
				fallbackCopy(text, done);
			});
		} else {
			fallbackCopy(text, done);
		}
	}

	function fallbackCopy(text, cb) {
		const ta = document.createElement("textarea");
		ta.value = text;
		ta.style.position = "fixed";
		ta.style.opacity = "0";
		document.body.appendChild(ta);
		ta.select();
		try { document.execCommand("copy"); } catch (e) {}
		document.body.removeChild(ta);
		if (cb) cb();
	}

	function call(method, args) {
		return new Promise(function (resolve, reject) {
			if (window.frappe && typeof frappe.call === "function") {
				frappe.call({
					method: method,
					args: args || {},
					callback: function (r) { resolve(r.message); },
					error: function (err) { reject(err); },
				});
			} else {
				reject(new Error("Frappe client library is unavailable."));
			}
		});
	}

	function initShell() {
		const app = document.getElementById("pxApp");
		const sidebar = document.getElementById("pxSidebar");
		const backdrop = document.getElementById("pxBackdrop");
		const menuBtn = document.getElementById("pxMenuBtn");
		const collapseBtn = document.getElementById("pxCollapseBtn");
		const profileBtn = document.getElementById("pxProfileBtn");
		const profileMenu = document.getElementById("pxProfileMenu");

		// Restore desktop sidebar collapse preference
		if (app && window.innerWidth >= 1024) {
			try {
				if (localStorage.getItem("px_sidebar_collapsed") === "1") {
					app.classList.add("sidebar-collapsed");
				}
			} catch (e) {}
		}

		if (collapseBtn && app) {
			collapseBtn.addEventListener("click", function () {
				const collapsed = app.classList.toggle("sidebar-collapsed");
				try {
					localStorage.setItem("px_sidebar_collapsed", collapsed ? "1" : "0");
				} catch (e) {}
			});
		}

		function closeMobileSidebar() {
			if (sidebar) sidebar.classList.remove("open");
			if (backdrop) backdrop.classList.remove("open");
			if (menuBtn) {
				menuBtn.setAttribute("aria-expanded", "false");
			}
		}

		if (menuBtn && sidebar && backdrop) {
			menuBtn.addEventListener("click", function () {
				const open = sidebar.classList.toggle("open");
				backdrop.classList.toggle("open", open);
				menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
			});
			backdrop.addEventListener("click", function () {
				closeMobileSidebar();
				if (menuBtn) menuBtn.focus();
			});
		}

		if (profileBtn && profileMenu) {
			profileBtn.addEventListener("click", function (e) {
				e.stopPropagation();
				const open = profileMenu.classList.toggle("open");
				profileBtn.setAttribute("aria-expanded", open ? "true" : "false");
			});
			document.addEventListener("click", function () {
				profileMenu.classList.remove("open");
				profileBtn.setAttribute("aria-expanded", "false");
			});
		}

		document.addEventListener("keydown", function (e) {
			if (e.key === "Escape") {
				closeMobileSidebar();
				if (profileMenu) profileMenu.classList.remove("open");
				if (profileBtn) profileBtn.setAttribute("aria-expanded", "false");
			}
		});

		// Delegated copy serial button handler
		document.addEventListener("click", function (e) {
			const btn = e.target.closest("[data-copy-serial]");
			if (btn) {
				copyText(btn.getAttribute("data-copy-serial"), btn);
			}
		});
	}

	function initFeaturedSwitcher() {
		const dataEl = document.getElementById("pxFeaturedData");
		if (!dataEl) return;
		let items;
		try { items = JSON.parse(dataEl.textContent || "[]"); } catch (e) { return; }
		if (!Array.isArray(items) || items.length < 2) return;

		const tabs = document.querySelectorAll(".px-tv-tab[data-idx]");
		const imgEl = document.getElementById("pxFeatImg");
		const modelEl = document.getElementById("pxFeatModel");
		const serialCodeEl = document.getElementById("pxFeatSerialCode");
		const serialBtnEl = document.getElementById("pxFeatSerialBtn");
		const badgeEl = document.getElementById("pxFeatBadge");
		const purchaseEl = document.getElementById("pxFeatPurchase");
		const installEl = document.getElementById("pxFeatInstall");
		const dealerEl = document.getElementById("pxFeatDealer");
		const daysEl = document.getElementById("pxFeatDays");
		const expEl = document.getElementById("pxFeatExp");
		const progWrap = document.getElementById("pxFeatProg");
		const progFill = document.getElementById("pxFeatProgFill");
		const detailsBtn = document.getElementById("pxFeatDetailsBtn");

		tabs.forEach(function (tab) {
			tab.addEventListener("click", function () {
				const p = items[Number(tab.getAttribute("data-idx"))];
				if (!p) return;
				tabs.forEach(function (t) {
					t.classList.remove("active");
					t.setAttribute("aria-selected", "false");
				});
				tab.classList.add("active");
				tab.setAttribute("aria-selected", "true");

				if (imgEl) {
					imgEl.src = p.image || FALLBACK_IMAGE;
					imgEl.alt = p.product_name || p.item_code || "Pixtron Smart TV";
				}
				if (modelEl) modelEl.textContent = p.product_name || p.item_code;
				if (serialCodeEl) serialCodeEl.textContent = p.serial_no;
				if (serialBtnEl) serialBtnEl.setAttribute("data-copy-serial", p.serial_no);
				if (badgeEl) badgeEl.outerHTML = renderBadge(p.warranty_status).replace("<span ", '<span id="pxFeatBadge" ');
				if (purchaseEl) purchaseEl.textContent = formatDate(p.purchase_date);
				if (installEl) installEl.textContent = p.installation_status || "Not Requested";
				if (dealerEl) dealerEl.textContent = p.dealer_name || "Pixtron Direct";
				if (daysEl) daysEl.textContent = remainingText(p.remaining_days);
				if (expEl) expEl.textContent = p.warranty_expiry_date ? "Expires " + formatDate(p.warranty_expiry_date) : "Not registered";
				if (progWrap && progFill) {
					const pct = remainingPercent(p.progress_percent, p.remaining_days, p.warranty_duration_days);
					const c = ["green", "orange", "red", "grey"].includes(p.warranty_color) ? p.warranty_color : "grey";
					progWrap.setAttribute("aria-valuenow", String(pct));
					progFill.className = "px-progress-fill " + c;
					progFill.style.width = pct + "%";
				}
				if (detailsBtn) {
					detailsBtn.href = "/pixtron-portal/product-details?serial_no=" + encodeURIComponent(p.serial_no);
				}
				const actionsWrap = document.getElementById("pxFeatActions");
				if (actionsWrap) {
					const detailUrl = "/pixtron-portal/product-details?serial_no=" + encodeURIComponent(p.serial_no);
					let aHtml =
						'<a id="pxFeatDetailsBtn" href="' + detailUrl + '" class="px-btn px-btn-primary"><span>View Details</span></a>' +
						'<a href="/pixtron-portal/warranty-tracking" class="px-btn px-btn-secondary"><span>Warranty Tracking</span></a>';
					if (p.can_register_warranty) {
						aHtml += '<a href="/register-warranty" class="px-btn px-btn-secondary"><span>Register Warranty</span></a>';
					}
					if (p.can_request_installation) {
						aHtml += '<a href="/installation-request" class="px-btn px-btn-secondary"><span>Request Installation</span></a>';
					} else if (p.can_track_installation) {
						aHtml += '<a href="' + detailUrl + '#installation" class="px-btn px-btn-secondary"><span>Track Installation</span></a>';
					}
					if (p.can_request_service) {
						aHtml += '<a href="' + detailUrl + '#service-history" class="px-btn px-btn-ghost"><span>View Service History</span></a>';
					}
					actionsWrap.innerHTML = aHtml;
				}
			});
		});
	}

	function initLifecycle() {
		const list = document.getElementById("pxLifecycle");
		if (!list) return;
		list.querySelectorAll(".px-lc-toggle").forEach(function (btn) {
			btn.addEventListener("click", function () {
				const item = btn.closest(".px-lc-item");
				if (!item) return;
				const expanded = item.classList.toggle("expanded");
				btn.setAttribute("aria-expanded", expanded ? "true" : "false");
			});
		});

		const filterBar = document.getElementById("pxLifecycleFilters");
		if (filterBar) {
			filterBar.querySelectorAll("[data-cat]").forEach(function (pill) {
				pill.addEventListener("click", function () {
					filterBar.querySelectorAll("[data-cat]").forEach(function (x) { x.classList.remove("active"); });
					pill.classList.add("active");
					const cat = pill.getAttribute("data-cat");
					list.querySelectorAll(".px-lc-item").forEach(function (item) {
						item.classList.toggle("is-hidden", cat !== "all" && item.getAttribute("data-cat") !== cat);
					});
				});
			});
		}
	}

	document.addEventListener("DOMContentLoaded", function () {
		initShell();
		initFeaturedSwitcher();
		initLifecycle();
	});

	return {
		FALLBACK_IMAGE: FALLBACK_IMAGE,
		escapeHtml: escapeHtml,
		formatDate: formatDate,
		renderBadge: renderBadge,
		renderProgress: renderProgress,
		remainingPercent: remainingPercent,
		remainingText: remainingText,
		renderMedia: renderMedia,
		renderCopySerial: renderCopySerial,
		showToast: showToast,
		call: call,
	};
})();
