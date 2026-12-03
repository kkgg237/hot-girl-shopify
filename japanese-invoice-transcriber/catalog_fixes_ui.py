"""Website Audit → "Weekly report & fixes" panel.

Shows the latest weekly catalogue report (or a fresh scan), grouped like the
email. Tick products — or select all in a group — review the before → after,
confirm, and the fixes are applied to Shopify. Every batch can be undone except
deletes.

Like the other audit panels, nothing touches Shopify on a plain rerun: reading
happens only on Scan, writing only after the confirm step.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

import catalog_fixes as cf

_REPORT = "cf_report"          # {"generated", "source", "findings": [...]}
_GROUP = "cf_group"
_CONFIRM = "cf_confirm"        # list of finding keys awaiting confirmation
_VER = "cf_editor_ver"         # bump to reset the checkbox editor
_PRESELECT = "cf_preselect"    # {group: bool} — "select all" state, kept until cleared/applied
_FLASH = "cf_flash"

GROUP_LABELS = [
    ("publish", "Ready to publish"),
    ("delete", "Should be deleted"),
    ("wrong_vendor", "Wrong vendor"),
    ("vintage", "Should be Vintage"),
    ("spelling", "Brand spelling"),
    ("wording", "Title wording"),
]


def _key(f: dict) -> str:
    return f"{f['id']}|{f['group']}|{f['issue']}"


def _load_latest() -> None:
    data = cf.latest_report()
    if data:
        st.session_state[_REPORT] = {"generated": data.get("generated"), "findings": data.get("findings", []),
                                     "source": f"weekly report ({data.get('generated', '')})"}


def _scan_now() -> None:
    from catalog_report import build_report, fetch_products, GROUPS
    with st.spinner("Reading every product from Shopify (a minute or two)..."):
        rep = build_report(fetch_products())
    st.session_state[_REPORT] = {"generated": rep["generated"], "source": f"scan ({rep['generated']})",
                                 "findings": [r for k, _, _ in GROUPS for r in rep["groups"].get(k, [])]}


def _flash(kind: str, msg: str) -> None:
    st.session_state[_FLASH] = (kind, msg)


def render_catalog_fixes_panel() -> None:
    st.markdown("Products the weekly report flagged, grouped like the email. Tick what you want fixed, "
                "review, confirm. Nothing changes on Shopify until you confirm.")
    flash = st.session_state.pop(_FLASH, None)
    if flash:
        getattr(st, flash[0])(flash[1])

    # ---- source -------------------------------------------------------------
    if _REPORT not in st.session_state and st.query_params.get("mode") == "catalog":
        _load_latest()
    c1, c2, c3 = st.columns([1, 1, 2])
    latest = cf.latest_report()
    with c1:
        if st.button("Load latest weekly report", key="cf_load", disabled=latest is None, width="stretch"):
            _load_latest()
            st.session_state.pop(_CONFIRM, None)
    with c2:
        if st.button("Scan Shopify now", key="cf_scan", width="stretch"):
            _scan_now()
            st.session_state.pop(_CONFIRM, None)
    rep = st.session_state.get(_REPORT)
    with c3:
        if rep:
            st.caption(f"Showing: {rep['source']}. Fixes re-check each product live before changing it.")
        else:
            st.caption("Load Sunday's report, or scan now (reads every product; a minute or two).")
    if not rep:
        _render_history()
        return

    findings = rep["findings"]
    counts = {g: sum(1 for f in findings if f["group"] == g) for g, _ in GROUP_LABELS}
    labels = {g: f"{label} ({counts[g]})" for g, label in GROUP_LABELS}
    group = st.radio("Group", [g for g, _ in GROUP_LABELS], format_func=labels.get, horizontal=True, key=_GROUP)
    rows = [f for f in findings if f["group"] == group]
    q = st.text_input("Filter (title, vendor or issue)", key=f"cf_filter_{group}", placeholder="e.g. Cavalli")
    if q:
        ql = q.lower()
        rows = [f for f in rows if ql in f"{f['title']} {f['vendor']} {f['issue']}".lower()]
    if not rows:
        st.success("Nothing to fix in this group.")
        _render_history()
        return

    is_pub = group == "publish"
    if is_pub:
        n_ok = sum(1 for f in rows if f.get("qa_ok"))
        st.caption(f"{n_ok} of {len(rows)} pass QA. Fix the others first (vendor/title in the other groups; "
                   "descriptions and measurements in the Unstandardized Descriptions / Missing Sizing tabs), "
                   "then rescan.")
        if st.checkbox("Only show products that pass QA", key="cf_pub_ok_only"):
            rows = [f for f in rows if f.get("qa_ok")]
            if not rows:
                st.info("Nothing passes QA yet.")
                _render_history()
                return

    # ---- selection ----------------------------------------------------------
    selectable = [f for f in rows if f.get("qa_ok")] if is_pub else rows
    b1, b2, _ = st.columns([1, 1, 3])
    with b1:
        if st.button(f"Select all {len(selectable)}" + (" that pass QA" if is_pub else " shown"),
                     key=f"cf_all_{group}", width="stretch", disabled=not selectable):
            st.session_state.setdefault(_PRESELECT, {})[group] = True
            st.session_state[_VER] = st.session_state.get(_VER, 0) + 1
    with b2:
        if st.button("Clear selection", key=f"cf_none_{group}", width="stretch"):
            st.session_state.setdefault(_PRESELECT, {})[group] = False
            st.session_state[_VER] = st.session_state.get(_VER, 0) + 1
    pre = st.session_state.get(_PRESELECT, {}).get(group, False)
    df = pd.DataFrame([{
        "Fix": bool(pre) and (f.get("qa_ok", True)),
        "Product": f["title"], "Vendor": f["vendor"], "Status": f["status"], "Qty": f["quantity"],
        "Issue": f["issue"], "Change": f["change"], "QA": f.get("qa", ""), "Shopify": f["admin_url"], "_key": _key(f),
    } for f in rows])
    cols = ["Fix", "Product", "Vendor", "Status", "Qty"] + (["QA"] if is_pub else ["Issue"]) + ["Change", "Shopify"]
    edited = st.data_editor(
        df, key=f"cf_editor_{group}_{st.session_state.get(_VER, 0)}", hide_index=True, width="stretch",
        disabled=[c for c in df.columns if c != "Fix"], column_order=cols,
        column_config={
            "Fix": st.column_config.CheckboxColumn("Fix", width="small"),
            "Shopify": st.column_config.LinkColumn("Shopify", display_text="open", width="small"),
            "Change": st.column_config.TextColumn("Change", width="large"),
        },
    )
    chosen = set(edited.loc[edited["Fix"], "_key"])
    by_key = {_key(f): f for f in rows}
    sel = [by_key[k] for k in chosen if k in by_key]
    blocked = [f for f in sel if f.get("qa_ok") is False]
    if blocked:
        st.warning(f"{len(blocked)} ticked product(s) don't pass QA and will be skipped: "
                   + "; ".join(f"{f['title'][:40]} ({f['qa']})" for f in blocked[:5]))
        sel = [f for f in sel if f.get("qa_ok") is not False]

    if st.button(f"Review {len(sel)} fix{'es' if len(sel) != 1 else ''}", key="cf_review",
                 type="primary", disabled=not sel):
        st.session_state[_CONFIRM] = [_key(f) for f in sel]

    # ---- confirm + apply ----------------------------------------------------
    pending_keys = st.session_state.get(_CONFIRM)
    if pending_keys:
        all_by_key = {_key(f): f for f in findings}
        pending = [all_by_key[k] for k in pending_keys if k in all_by_key]
        n_del = sum(1 for f in pending if any(o.get("op") == "delete" for o in f["ops"]))
        with st.container(border=True):
            st.markdown(f"**Apply {len(pending)} fix{'es' if len(pending) != 1 else ''} "
                        f"to {len({f['id'] for f in pending})} product(s)?**")
            if n_del:
                st.warning(f"{n_del} product(s) will be **permanently deleted**. Deletes can't be undone.")
            for f in pending[:15]:
                st.markdown(f"- {f['title']} — {f['change']}")
            if len(pending) > 15:
                st.caption(f"+ {len(pending) - 15} more")
            y, n = st.columns(2)
            with y:
                label = f"Yes, apply {len(pending)}" + (f" (incl. {n_del} delete{'s' if n_del != 1 else ''})" if n_del else "")
                go = st.button(label, key="cf_yes", type="primary", width="stretch")
            with n:
                if st.button("Cancel", key="cf_no", width="stretch"):
                    st.session_state.pop(_CONFIRM, None)
                    st.rerun()
        if go:
            bar = st.progress(0.0, text="Applying...")
            res = cf.apply_findings(pending, progress=lambda frac, txt: bar.progress(frac, text=txt))
            done_ids = {r["id"] for r in res["results"]}
            failed_ids = {f["id"] for f in res["failed"]}
            # Fixed (or already fine) findings leave the list; failures stay.
            rep["findings"] = [f for f in findings if not (_key(f) in set(pending_keys) and f["id"] not in failed_ids)]
            st.session_state.pop(_CONFIRM, None)
            st.session_state.pop(_PRESELECT, None)
            st.session_state[_VER] = st.session_state.get(_VER, 0) + 1
            msg = (f"Done: {res['changed']} changed, {res['deleted']} deleted, "
                   f"{res['unchanged']} already fine, {len(res['failed'])} failed. Batch {res['batch']}.")
            if res["failed"]:
                msg += " Failed: " + "; ".join(f"{x.get('title', x['id'])}: {x['error']}" for x in res["failed"][:5])
            _flash("warning" if res["failed"] else "success", msg)
            st.rerun()

    _render_history()


def _render_history() -> None:
    batches = cf.list_batches(limit=8)
    if not batches:
        return
    with st.expander("Recent fix batches (undo)"):
        for b in batches:
            c1, c2 = st.columns([4, 1])
            with c1:
                when = datetime.fromisoformat(b["ts"]).strftime("%b %d, %H:%M")
                st.markdown(f"**{when}** · {b['changed']} changed, {b['deleted']} deleted"
                            + (" · undone" if b["undone"] else ""))
            with c2:
                if b["changed"] and not b["undone"]:
                    if st.button("Undo", key=f"cf_undo_{b['batch']}", width="stretch"):
                        with st.spinner("Restoring..."):
                            out = cf.undo_batch(b["batch"])
                        msg = f"Undo: restored {out['restored']}, skipped {len(out['skipped'])}, failed {len(out['failed'])}."
                        if out["skipped"]:
                            msg += " Skipped ones were edited again or deleted since."
                        _flash("success" if not out["failed"] else "warning", msg)
                        st.rerun()
        st.caption("Deleted products can't be restored. Undo skips products edited again since the fix.")
