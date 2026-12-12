/* ═══════════════════════════════════════════════════════════════════════
   BB Academy — Kit Checklist
   ───────────────────────────────────────────────────────────────────────
   Renders the "Kit Checklist" HTML field on Student Admission Form and
   Student. The rows themselves live in the hidden `kit_items` table
   (Student Kit Item); this is only a friendlier way to fill it in.

   Usage:  frappe.require("/assets/bb_tution_management/js/kit_checklist.js",
             () => bb_kit_checklist.render(frm));
   ═══════════════════════════════════════════════════════════════════════ */

window.bb_kit_checklist = (() => {
	const ITEMS = ["Uniform", "Game Card", "Bag", "File"];
	const ICONS = { Uniform: "👕", "Game Card": "🪪", Bag: "🎒", File: "📁" };
	const TABLE = "kit_items";
	const HTML_FIELD = "kit_checklist_html";

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

	function find_row(frm, item) {
		return (frm.doc[TABLE] || []).find((r) => r.item === item);
	}

	function get_or_add_row(frm, item) {
		let row = find_row(frm, item);
		if (!row) {
			row = frm.add_child(TABLE, { item });
		}
		return row;
	}

	function is_editable(frm) {
		return frm.doc.docstatus === 0 && !!(frm.perm && frm.perm[0] && frm.perm[0].write);
	}

	function ensure_rows(frm) {
		// Only on an unsaved/draft admission: add the four rows up front so the
		// table is complete before the first save. Existing Students get theirs
		// on their next save (server side) -- adding them here would mark the
		// form dirty just by opening it.
		if (!frm.is_new() || frm.doc.docstatus !== 0) return;
		ITEMS.forEach((item) => get_or_add_row(frm, item));
	}

	function set(frm, item, field, value) {
		const row = get_or_add_row(frm, item);
		const updates = { [field]: value };
		if (field === "status") {
			updates.given_date = value === "Given" ? (row.given_date || frappe.datetime.get_today()) : null;
		}
		Object.entries(updates).forEach(([k, v]) => frappe.model.set_value(row.doctype, row.name, k, v));
	}

	function summary(frm) {
		const rows = ITEMS.map((item) => find_row(frm, item) || {});
		const given = rows.filter((r) => r.status === "Given").length;
		const pending = ITEMS.filter((item, i) => rows[i].status === "Not Given");
		const unmarked = ITEMS.filter((item, i) => !rows[i].status);
		return { given, pending, unmarked };
	}

	function status_cell(frm, item, row, editable) {
		const status = row.status || "";
		if (!editable) {
			if (!status) return `<span class="text-muted">${__("Not recorded")}</span>`;
			const cls = status === "Given" ? "green" : "orange";
			return `<span class="indicator-pill ${cls}">${__(status)}</span>`;
		}
		const btn = (value, cls) => `
			<button type="button" class="btn btn-xs kit-status-btn ${status === value ? cls : "btn-default"}"
				data-item="${esc(item)}" data-status="${value}">${__(value)}</button>`;
		return `<div class="btn-group" role="group">${btn("Given", "btn-success")}${btn("Not Given", "btn-warning")}</div>`;
	}

	function render(frm) {
		const field = frm.fields_dict[HTML_FIELD];
		if (!field) return;

		ensure_rows(frm);
		const editable = is_editable(frm);
		const is_admission = frm.doctype === "Student Admission Form";

		const body = ITEMS.map((item, i) => {
			const row = find_row(frm, item) || {};
			const needs_size = item === "Uniform";
			const size_missing = needs_size && !row.size && editable;
			const size_cell = !needs_size
				? `<span class="text-muted">—</span>`
				: editable
					? `<input type="text" class="form-control input-xs kit-input ${size_missing ? "kit-missing" : ""}"
						data-item="${esc(item)}" data-field="size" value="${esc(row.size)}"
						placeholder="${__("e.g. 28, M, XL")}">`
					: esc(row.size) || `<span class="text-muted">—</span>`;
			const count_cell = !needs_size
				? `<span class="text-muted">—</span>`
				: editable
					? `<input type="number" min="0" step="1" class="form-control input-xs kit-input kit-count"
						data-item="${esc(item)}" data-field="count" value="${row.count ? esc(row.count) : ""}"
						placeholder="${__("Qty")}">`
					: (row.count ? esc(row.count) : `<span class="text-muted">—</span>`);
			const remarks_cell = editable
				? `<input type="text" class="form-control input-xs kit-input"
					data-item="${esc(item)}" data-field="remarks" value="${esc(row.remarks)}"
					placeholder="${__("Optional")}">`
				: esc(row.remarks);
			const row_cls = row.status === "Given" ? "kit-row-given" : row.status === "Not Given" ? "kit-row-pending" : "";
			return `
				<tr class="${row_cls}">
					<td class="text-muted">${i + 1}</td>
					<td><span class="kit-icon">${ICONS[item]}</span> <b>${__(item)}</b>${needs_size ? ` <span class="text-danger">*</span>` : ""}</td>
					<td>${size_cell}</td>
					<td>${count_cell}</td>
					<td>${status_cell(frm, item, row, editable)}</td>
					<td>${row.given_date ? frappe.datetime.str_to_user(row.given_date) : `<span class="text-muted">—</span>`}</td>
					<td>${remarks_cell}</td>
				</tr>`;
		}).join("");

		const s = summary(frm);
		let note = `<b>${s.given}</b> / ${ITEMS.length} ${__("given")}`;
		if (s.pending.length) {
			note += ` · <span class="text-warning">${__("Pending")}: ${s.pending.map((x) => __(x)).join(", ")}</span>`;
		}
		if (s.unmarked.length && is_admission && editable) {
			note += ` · <span class="text-danger">${__("To mark before submit")}: ${s.unmarked.map((x) => __(x)).join(", ")}</span>`;
		}
		const help = is_admission
			? __("Mark each item Given or Not Given. Items not given are carried to the Student record, where they can be marked Given later.")
			: __("Items marked Not Given at admission are pending. Mark them Given when handed over, then save.");

		field.$wrapper.html(`
			<style>
				.bb-kit-table { margin-bottom: 6px; }
				.bb-kit-table th { font-weight: 600; color: var(--text-muted); font-size: 12px; white-space: nowrap; }
				.bb-kit-table td { vertical-align: middle !important; }
				.bb-kit-table .kit-icon { font-size: 16px; }
				.bb-kit-table .kit-row-given { background: var(--bg-green, #e4f5e9); }
				.bb-kit-table .kit-row-pending { background: var(--bg-orange, #fff1e7); }
				.bb-kit-table .kit-input { max-width: 180px; }
				.bb-kit-table .kit-count { max-width: 80px; }
				.bb-kit-table .kit-missing { border-color: var(--red-500, #e03636); }
			</style>
			<div class="bb-kit-checklist">
				<div class="text-muted small" style="margin-bottom:8px">${help}</div>
				<table class="table table-bordered bb-kit-table">
					<thead><tr>
						<th style="width:36px">#</th>
						<th>${__("Item")}</th>
						<th>${__("Size")}</th>
						<th>${__("Count")}</th>
						<th>${__("Status")}</th>
						<th>${__("Given Date")}</th>
						<th>${__("Remarks")}</th>
					</tr></thead>
					<tbody>${body}</tbody>
				</table>
				<div class="small">${note}</div>
			</div>`);

		if (!editable) return;

		field.$wrapper.find(".kit-status-btn").on("click", function () {
			const item = $(this).data("item");
			const status = $(this).data("status");
			const row = find_row(frm, item) || {};
			// Clicking the active button again clears the mark.
			set(frm, item, "status", row.status === status ? "" : status);
			render(frm);
		});

		field.$wrapper.find(".kit-input").on("change", function () {
			const fieldname = $(this).data("field");
			let value = ($(this).val() || "").trim();
			if (fieldname === "count") value = Math.max(0, cint(value)) || null;
			set(frm, $(this).data("item"), fieldname, value);
			if ($(this).data("field") === "size") $(this).toggleClass("kit-missing", !$(this).val());
		});
	}

	function pending_items(frm) {
		return ITEMS.filter((item) => (find_row(frm, item) || {}).status === "Not Given");
	}

	return { render, pending_items, ITEMS };
})();
