from flask import Flask, render_template, request, jsonify, send_from_directory, url_for, send_file
import io
from pydantic import ValidationError
import re
import uuid
from datetime import datetime
import pandas as pd
import os

from models import (
    LOECriteriaRequest,
    LaunchCriteriaRequest,
    LOEResponse,
    LaunchResponse,
    LaunchType,
    CriteriaValuesResponse
)
from data_processing.load_data import DataLoader

app = Flask(__name__, static_folder='static', template_folder='templates')

# Initialize data loader
data_loader = DataLoader()


def build_display_info_from_df(df):
    """Produce display_df, fixed_display_cols, flag_only_cols, weighted_rank_column from a saved DataFrame."""
    # Precompute fixed-suffixed columns present in the saved file
    fixed_excel_cols = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed')]

    # Detect flag-like columns: those with an underscore and numeric-like values (0/0.5/1)
    flag_candidates = []
    for col in df.columns:
        if '_' not in str(col):
            continue
        try:
            nums = pd.to_numeric(df[col], errors='coerce').dropna().unique()
            allowed = set([0.0, 0.5, 1.0])
            if len(nums) == 0:
                continue
            if set([float(x) for x in nums]) <= allowed:
                flag_candidates.append(col)
        except Exception:
            continue

    # Group flag columns by prefix (text before first underscore)
    flag_groups = {}
    for col in flag_candidates:
        prefix, _, suffix = col.partition('_')
        flag_groups.setdefault(prefix, []).append((col, suffix))
    # Map from flag prefix -> list of display column names created from that prefix
    prefix_to_display = {}

    candidate_fields = [
        ('Therapy', 'Therapy area'),
        ('Indication', 'Indication'),
        ('Route of Administration', 'Route of Administration'),
        ('Launch date', 'Launch date'),
        ("USA Net sales", "USA Net sales by Brand  (recent FY'24)"),
        ("WW Net sales", "WW Net sales by Brand  (recent FY'24)")
    ]

    desired = {}
    for disp_name, excel_name in candidate_fields:
        has_flag = False
        for prefix in flag_groups.keys():
            p = str(prefix).strip().casefold()
            if p == disp_name.strip().casefold() or (excel_name and p in str(excel_name).casefold()):
                has_flag = True
                break

        has_fixed = any((isinstance(c, str) and c.strip().casefold().endswith('_fixed') and disp_name.strip().casefold() in c.strip().casefold()) for c in df.columns)

        has_raw = False
        if excel_name:
            for col in df.columns:
                try:
                    if isinstance(col, str) and excel_name.strip().casefold() in col.strip().casefold():
                        has_raw = True
                        break
                except Exception:
                    continue

        if re.search(r'\blaunch\b|\bsales\b', disp_name, re.IGNORECASE):
            if has_fixed or has_raw:
                desired[disp_name] = excel_name
        else:
            if has_flag or has_fixed or has_raw:
                desired[disp_name] = excel_name

    display_df = pd.DataFrame(index=df.index)
    used_prefixes = set()

    def find_best_column(df_cols, target_name):
        if not target_name:
            return None
        # exact match first
        for col in df_cols:
            try:
                if col == target_name:
                    return col
            except Exception:
                continue
        t = str(target_name).strip().casefold()
        for col in df_cols:
            try:
                if isinstance(col, str) and col.strip().casefold() == t:
                    return col
            except Exception:
                continue
        for col in df_cols:
            try:
                if isinstance(col, str) and t in col.strip().casefold():
                    return col
            except Exception:
                continue
        return None
    
    def _normalize_name(s):
        """Normalize column/display names for fuzzy matching.

        - None/empty -> ''
        - casefold
        - remove non-alphanumerics
        - collapse whitespace
        """
        if not s:
            return ''
        try:
            t = str(s).strip().casefold()
            # replace non-alphanumeric with space
            t = re.sub(r'[^0-9a-z]+', ' ', t)
            # collapse whitespace
            t = re.sub(r'\s+', ' ', t).strip()
            return t
        except Exception:
            return str(s).strip().casefold()

    def find_best_column(df_cols, target_name):
        # fallback robust matcher using normalization
        if not target_name:
            return None
        # exact checks first
        for col in df_cols:
            try:
                if col == target_name:
                    return col
            except Exception:
                continue
        t_raw = str(target_name).strip()
        t = t_raw.casefold()
        for col in df_cols:
            try:
                if isinstance(col, str) and col.strip().casefold() == t:
                    return col
            except Exception:
                continue

        # normalized matching: compare alphanumeric-only normalized forms
        nt = _normalize_name(t_raw)
        if nt:
            for col in df_cols:
                try:
                    if not isinstance(col, str):
                        continue
                    nc = _normalize_name(col)
                    if nc == nt:
                        return col
                except Exception:
                    continue

            # substring normalized match
            for col in df_cols:
                try:
                    if not isinstance(col, str):
                        continue
                    nc = _normalize_name(col)
                    if nt in nc or nc in nt:
                        return col
                except Exception:
                    continue

        # simple substring fallback on casefold
        for col in df_cols:
            try:
                if isinstance(col, str) and t in col.strip().casefold():
                    return col
            except Exception:
                continue
        return None

    def match_flag_group_for(desired_name, excel_name):
        t1 = (desired_name or '').strip().casefold()
        t2 = (excel_name or '').strip().casefold()
        for prefix in flag_groups.keys():
            p = str(prefix or '').strip().casefold()
            if p == t1 or p == t2 or p in t2 or t2 in p or p in t1 or t1 in p:
                return prefix
        return None

    for disp_name, excel_name in desired.items():
        matched_prefix = match_flag_group_for(disp_name, excel_name)
        if not matched_prefix and re.search(r'\b(sales|date|launch)\b', str(disp_name), re.IGNORECASE):
            t_excel = (excel_name or '').strip().casefold()
            for prefix in flag_groups.keys():
                p_cf = str(prefix or '').strip().casefold()
                if any(k in p_cf for k in ('sales', 'usa', 'date', 'launch')) or (t_excel and (t_excel in p_cf or p_cf in t_excel)):
                    matched_prefix = prefix
                    break

        if matched_prefix and matched_prefix in flag_groups:
            cols_and_suffixes = flag_groups[matched_prefix]
            cols_only = [c for c, s in cols_and_suffixes]
            flags_df = df[cols_only].fillna(0)
            try:
                flags_num = flags_df.apply(pd.to_numeric, errors='coerce').fillna(0)
            except Exception:
                flags_num = flags_df

            is_value_type = False
            if re.search(r'\b(launch|sales|date)\b', str(disp_name), re.IGNORECASE):
                is_value_type = True
            if not is_value_type and matched_prefix:
                try:
                    if re.search(r'\b(launch|sales|date)\b', str(matched_prefix), re.IGNORECASE):
                        is_value_type = True
                except Exception:
                    pass


            if is_value_type:
                # Prefer a column named like the matched flag prefix first (case-insensitive),
                # then fall back to the excel_name. For fixed variants, prefer prefix_fixed then excel_name_fixed.
                raw_candidate = None
                if matched_prefix:
                    raw_candidate = find_best_column(df.columns, matched_prefix)
                if not raw_candidate and excel_name:
                    raw_candidate = find_best_column(df.columns, excel_name)

                # Try _fixed variants: prefer matched_prefix_fixed, then excel_name_fixed
                fixed_candidate = None
                if matched_prefix:
                    fixed_candidate = find_best_column(df.columns, f"{matched_prefix}_fixed")
                if not fixed_candidate and excel_name:
                    fixed_candidate = find_best_column(df.columns, f"{excel_name}_fixed")

                value_series = None
                if raw_candidate and raw_candidate in df.columns:
                    value_series = df[raw_candidate]
                elif fixed_candidate and fixed_candidate in df.columns:
                    value_series = df[fixed_candidate]
                else:
                    value_series = pd.Series([None] * len(df), index=df.index)

                derived_vals = []
                for idx, row in flags_num.iterrows():
                    try:
                        mv = row.max()
                    except Exception:
                        mv = 0
                    # Show value only when the flag indicates explicit selection (flag == 1.0)
                    if pd.isna(mv) or float(mv) != 1.0:
                        derived_vals.append('-')
                    else:
                        v = value_series.get(idx, None)
                        if pd.isna(v) or v is None:
                            derived_vals.append('-')
                        else:
                            derived_vals.append(str(v))

                display_df[disp_name] = derived_vals
                used_prefixes.add(matched_prefix)
            else:
                derived = []
                for idx, row in flags_num.iterrows():
                    try:
                        mv = row.max()
                    except Exception:
                        mv = 0
                    if pd.isna(mv) or mv <= 0:
                        derived.append('-')
                    else:
                        matches = [s for (c, s) in cols_and_suffixes if float(row.get(c, 0)) == float(mv)]
                        if matches:
                            derived.append('; '.join(matches))
                        else:
                            derived.append('-')

                display_df[disp_name] = derived
                used_prefixes.add(matched_prefix)
        else:
            fixed_candidate = None
            if excel_name:
                fixed_candidate = find_best_column(df.columns, f"{excel_name}_fixed")

            if fixed_candidate:
                display_df[disp_name] = df[fixed_candidate].fillna('')
                used_prefixes.add(fixed_candidate)
            else:
                raw_candidate = find_best_column(df.columns, excel_name) if excel_name else None
                if raw_candidate:
                    display_df[disp_name] = df[raw_candidate].fillna('')
                    used_prefixes.add(raw_candidate)
                else:
                    pass

    # Post-process value-like primary fields (Launch/Sales/Date) to ensure we show
    # the raw/_fixed value when the corresponding flag indicates explicit selection (flag == 1.0).
    # This overrides any earlier suffix-aggregation if a suitable raw/_fixed column and flag group exist.
    for disp_name, excel_name in candidate_fields:
        try:
            if disp_name not in display_df.columns:
                continue
            # only apply to value-like fields
            if not re.search(r'\b(launch|sales|date)\b', str(disp_name), re.IGNORECASE):
                continue
            # find matching flag prefix
            matched_prefix = None
            t_excel = (excel_name or '').strip().casefold()
            for prefix in flag_groups.keys():
                p_cf = str(prefix or '').strip().casefold()
                if p_cf == t_excel or any(k in p_cf for k in ('sales', 'usa', 'date', 'launch')) or (t_excel and (t_excel in p_cf or p_cf in t_excel)):
                    matched_prefix = prefix
                    break

            # find raw or fixed candidate: prefer matched_prefix first, then excel_name.
            # For _fixed variants prefer matched_prefix_fixed then excel_name_fixed.
            raw_candidate = None
            if matched_prefix:
                raw_candidate = find_best_column(df.columns, matched_prefix)
            if not raw_candidate and excel_name:
                raw_candidate = find_best_column(df.columns, excel_name)

            fixed_candidate = None
            if matched_prefix:
                fixed_candidate = find_best_column(df.columns, f"{matched_prefix}_fixed")
            if not fixed_candidate and excel_name:
                fixed_candidate = find_best_column(df.columns, f"{excel_name}_fixed")

            if matched_prefix and matched_prefix in flag_groups and (raw_candidate or fixed_candidate):
                cols_and_suffixes = flag_groups[matched_prefix]
                cols_only = [c for c, s in cols_and_suffixes]
                flags_df = df[cols_only].fillna(0)
                try:
                    flags_num = flags_df.apply(pd.to_numeric, errors='coerce').fillna(0)
                except Exception:
                    flags_num = flags_df

                value_series = None
                if raw_candidate and raw_candidate in df.columns:
                    value_series = df[raw_candidate]
                elif fixed_candidate and fixed_candidate in df.columns:
                    value_series = df[fixed_candidate]

                if value_series is not None:
                    derived_vals = []
                    for idx, row in flags_num.iterrows():
                        try:
                            mv = row.max()
                        except Exception:
                            mv = 0
                        # require explicit selection (flag == 1.0)
                        if pd.isna(mv) or float(mv) != 1.0:
                            derived_vals.append('-')
                        else:
                            v = value_series.get(idx, None)
                            if pd.isna(v) or v is None:
                                derived_vals.append('-')
                            else:
                                derived_vals.append(str(v))

                    display_df[disp_name] = derived_vals
                    used_prefixes.add(matched_prefix)
        except Exception:
            continue

    for prefix, cols_and_suffixes in flag_groups.items():
        cols_only = [c for c, s in cols_and_suffixes]
        flags_df = df[cols_only].fillna(0)
        try:
            flags_num = flags_df.apply(pd.to_numeric, errors='coerce').fillna(0)
        except Exception:
            flags_num = flags_df
        # If the saved file contains a column named like the flag prefix (or prefix_fixed),
        # prefer showing that column's values for rows where the flag group indicates selection
        # (flag == 1.0). Otherwise, fall back to aggregating suffix labels as before.
        raw_candidate = find_best_column(df.columns, prefix)
        fixed_candidate = find_best_column(df.columns, f"{prefix}_fixed")

        if (raw_candidate and raw_candidate in df.columns) or (fixed_candidate and fixed_candidate in df.columns):
            value_series = None
            if raw_candidate and raw_candidate in df.columns:
                value_series = df[raw_candidate]
            elif fixed_candidate and fixed_candidate in df.columns:
                value_series = df[fixed_candidate]

            derived = []
            for idx, row in flags_num.iterrows():
                try:
                    mv = row.max()
                except Exception:
                    mv = 0
                # Show value only when explicit selection (flag == 1.0)
                if pd.isna(mv) or float(mv) != 1.0:
                    derived.append('-')
                else:
                    v = value_series.get(idx, None)
                    if pd.isna(v) or v is None:
                        derived.append('-')
                    else:
                        derived.append(str(v))

            display_df[prefix] = derived
            used_prefixes.add(prefix)
        else:
            derived = []
            for idx, row in flags_num.iterrows():
                try:
                    mv = row.max()
                except Exception:
                    mv = 0
                if pd.isna(mv) or mv <= 0:
                    derived.append('-')
                else:
                    matches = [s for (c, s) in cols_and_suffixes if float(row.get(c, 0)) == float(mv)]
                    if matches:
                        derived.append('; '.join(matches))
                    else:
                        derived.append('-')

            display_df[prefix] = derived

    # Weighted avg rank detection
    exact_rank_col = next((c for c in df.columns if isinstance(c, str) and c.strip().casefold() == 'weighted_average_rank'), None)
    rank_col_name = None
    if exact_rank_col:
        try:
            display_df[exact_rank_col] = df[exact_rank_col].fillna('').astype(str)
            rank_col_name = exact_rank_col
        except Exception:
            display_df[exact_rank_col] = df.get(exact_rank_col, pd.Series([''] * len(df))).astype(str)
            rank_col_name = exact_rank_col
    else:
        for col in df.columns:
            try:
                cname = str(col).casefold()
            except Exception:
                continue
            if 'weighted' in cname and 'rank' in cname:
                rank_col_name = col
                break
        if rank_col_name:
            try:
                display_df['Weighted Avg Rank'] = df[rank_col_name].fillna('').astype(str)
            except Exception:
                display_df['Weighted Avg Rank'] = df.get(rank_col_name, pd.Series([''] * len(df))).astype(str)

    # Finalize
    display_df = display_df.fillna('').astype(str)
    cols = list(display_df.columns)

    fixed_display_cols = []
    for fx in fixed_excel_cols:
        base = fx[:-6]
        match = None
        for disp in cols:
            if disp.strip().casefold() == base.strip().casefold() or base.strip().casefold() in disp.strip().casefold() or disp.strip().casefold() in base.strip().casefold():
                match = disp
                break
        if match:
            fixed_display_cols.append(match)
        else:
            fixed_display_cols.append(base)

    # Ensure actual fixed column values are present in display_df under the chosen display header
    for fx, header in zip(fixed_excel_cols, fixed_display_cols):
        try:
            if header not in display_df.columns and fx in df.columns:
                # Add the fixed column values using the header name chosen above
                display_df[header] = df[fx].fillna('').astype(str)
        except Exception:
            try:
                if header not in display_df.columns and fx in df.columns:
                    display_df[header] = df.get(fx, pd.Series([''] * len(df))).astype(str)
            except Exception:
                pass

    flag_only_cols = []
    for prefix in flag_groups.keys():
        if prefix in cols:
            flag_only_cols.append(prefix)
        else:
            title_pref = prefix
            if title_pref in cols:
                flag_only_cols.append(title_pref)

    allowed = [c for c in cols if (c in fixed_display_cols) or (c in flag_only_cols)]
    if 'Weighted Avg Rank' in cols and 'Weighted Avg Rank' not in allowed:
        allowed.append('Weighted Avg Rank')
    if exact_rank_col and exact_rank_col in cols and exact_rank_col not in allowed:
        allowed.append(exact_rank_col)
    if not allowed:
        allowed = cols

    display_df = display_df[allowed]
    return display_df, fixed_display_cols, flag_only_cols, (exact_rank_col or ('Weighted Avg Rank' if 'Weighted Avg Rank' in cols else None))

# Whitelist of allowed criteria columns (34 total) with their display names
ALLOWED_CRITERIA = [
    'therapy_area',
    'indication',
    'brand',
    'company',
    'regimen',
    'size_of_market_25_clarivate',
    'size_of_market_25_forecast',
    'pct_pats_approved_biomarker',
    'molecule',
    'molecule_type',
    'pct_25_mkt_generics',
    'direct_competitors',
    'indirect_competitors',
    'mechanism_of_action',
    'route_of_administration',
    'launch_date',
    'line',
    'biomarker_sub_segment',
    'trial',
    'warnings_bb',
    'rems_or_similar',
    'commercial_payer_mix',
    'medicare_payer_mix',
    'medicaid_payer_mix',
    'others_payer_mix',
    'access_restrictions_jun23',
    'access_restrictions_dec23',
    'access_restrictions_jun24',
    'access_restrictions_dec24',
    'access_restrictions_jun25',
    'efficacy_ranking',
    'safety_ranking',
    'usa_net_sales_fy24',
    'ww_net_sales_fy24'
]

# Mapping of snake_case to Excel column names (from column_mapping in /api/criteria-values)
CRITERIA_DISPLAY_NAMES = {
    'therapy_area': 'Therapy area',
    'indication': 'Indication',
    'brand': 'Brand',
    'company': 'Company',
    'regimen': 'Regimen',
    'size_of_market_25_clarivate': "Size of market in '25 (Clarivate)",
    'size_of_market_25_forecast': "Size of mkt in '25 from forecast",
    'pct_pats_approved_biomarker': '% of pats approved for biomarker',
    'molecule': 'Molecule',
    'molecule_type': 'Small molecule/biologics',
    'pct_25_mkt_generics': "% of '25 mkt being treated  w generics",
    'direct_competitors': 'Direct competitors (within MOA during launch)',
    'indirect_competitors': 'Indirect competitors',
    'mechanism_of_action': 'Mechanism of action',
    'route_of_administration': 'Route of Administration',
    'launch_date': 'Launch date',
    'line': 'Line',
    'biomarker_sub_segment': 'Biomarker/Sub segment',
    'trial': 'Trial',
    'warnings_bb': 'Warnings (BB)',
    'rems_or_similar': 'REMS or similar regulatory control',
    'commercial_payer_mix': 'Commercial_payer_mix',
    'medicare_payer_mix': 'Medicare_payer_mix',
    'medicaid_payer_mix': 'Medicaid_payer_mix',
    'others_payer_mix': 'Others_payer_mix',
    'access_restrictions_jun23': "Access restrictions-Jun'23",
    'access_restrictions_dec23': "Access restrictions-Dec'23",
    'access_restrictions_jun24': "Access restrictions-Jun'24",
    'access_restrictions_dec24': "Access restrictions-Dec'24",
    'access_restrictions_jun25': "Access restrictions-Jun'25",
    'efficacy_ranking': 'Efficacy Ranking',
    'safety_ranking': 'Safety Ranking',
    'usa_net_sales_fy24': "USA Net sales by Brand  (recent FY'24)",
    'ww_net_sales_fy24': "WW Net sales by Brand  (recent FY'24)"
}


@app.route('/')
def home():
    return render_template('home.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/contact')
def contact():
    return render_template('contact.html')


@app.route('/saved')
def saved():
    # List files in saved_output directory and pass to template
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    saved_files = []
    try:
        if os.path.exists(output_dir):
            for fname in os.listdir(output_dir):
                fpath = os.path.join(output_dir, fname)
                if os.path.isfile(fpath):
                    st = os.stat(fpath)
                    saved_files.append({
                        'name': fname,
                        'size_kb': round(st.st_size / 1024.0, 1),
                        'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
                        'mtime_ts': st.st_mtime
                    })
        # sort by modified timestamp desc (newest first)
        saved_files = sorted(saved_files, key=lambda x: x.get('mtime_ts', 0), reverse=True)
    except Exception as e:
        print(f"Error listing saved_output files: {e}")
        saved_files = []

    return render_template('saved.html', saved_files=saved_files)



@app.route('/saved_output/<path:filename>')
def download_saved_file(filename):
    """Serve files from the saved_output directory for download."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    if not os.path.exists(os.path.join(output_dir, filename)):
        return jsonify({'error': 'File not found'}), 404
    return send_from_directory(output_dir, filename, as_attachment=True)


# Delete saved file route
from flask import redirect, flash
@app.route('/delete_saved/<path:filename>', methods=['POST'])
def delete_saved_file(filename):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    file_path = os.path.join(output_dir, filename)
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
            # Optionally flash a message
            # flash(f"Deleted {filename}", "success")
        else:
            # flash(f"File not found: {filename}", "error")
            pass
    except Exception as e:
        print(f"Error deleting file {filename}: {e}")
        # flash(f"Error deleting file: {e}", "error")
    return redirect(url_for('saved'))


@app.route('/result')
def result():
    # If there are saved result files, show the most recent one by default.
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    try:
        if os.path.exists(output_dir):
            files = [f for f in os.listdir(output_dir) if os.path.isfile(os.path.join(output_dir, f))]
            if files:
                # sort by modified time, newest first
                files = sorted(files, key=lambda fn: os.path.getmtime(os.path.join(output_dir, fn)), reverse=True)
                latest = files[0]
                # reuse existing view_result_file logic
                return view_result_file(latest)
    except Exception as e:
        print(f"Error locating latest result file for /result: {e}")

    # Fallback: generic placeholder
    return render_template('result.html')


@app.route('/result/view/<path:filename>')
def view_result_file(filename):
    """Render a saved Excel result file in `result.html` as a table.

    Usage: /result/view/<filename>  where <filename> is a file in saved_output
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    file_path = os.path.join(output_dir, filename)

    if not os.path.exists(file_path):
        return render_template('result.html', table_columns=None, table_rows=None)

    try:
        # Try to read the sheet named 'Filtered Results' first, fallback to first sheet
        try:
            df = pd.read_excel(file_path, sheet_name='Filtered Results')
        except Exception:
            df = pd.read_excel(file_path, sheet_name=0)

        # Limit rows to a reasonable number (e.g., 2000) to avoid huge pages
        max_rows = 2000
        if len(df) > max_rows:
            df = df.head(max_rows)

        # Prefer centralized display-building helper to ensure consistent column names
        try:
            display_df, fixed_display_cols, flag_only_cols, weighted_rank_column = build_display_info_from_df(df)
            display_df = display_df.fillna('').astype(str)
            cols = list(display_df.columns)
            rows = display_df.to_dict(orient='records')
            # Diagnostic log: print chosen display columns and flag lists to server console
            try:
                print(f"[DEBUG] view_result_file: filename={filename}")
                print(f"[DEBUG] display_columns={cols}")
                print(f"[DEBUG] fixed_display_cols={fixed_display_cols}")
                print(f"[DEBUG] flag_only_cols={flag_only_cols}")
                print(f"[DEBUG] weighted_rank_column={weighted_rank_column}")
            except Exception:
                pass
            return render_template('result.html', table_columns=cols, table_rows=rows, filename=filename,
                                   fixed_columns=fixed_display_cols, flag_only_columns=flag_only_cols,
                                   weighted_rank_column=weighted_rank_column)
        except Exception:
            # fallback to legacy inline logic below if helper fails
            pass

        # Normalize column matching helper
        def find_best_column(df_cols, target_name):
            if not target_name:
                return None
            # exact match first
            for col in df_cols:
                try:
                    if col == target_name:
                        return col
                except Exception:
                    continue
            t = str(target_name).strip().casefold()
            for col in df_cols:
                try:
                    if isinstance(col, str) and col.strip().casefold() == t:
                        return col
                except Exception:
                    continue
            for col in df_cols:
                try:
                    if isinstance(col, str) and t in col.strip().casefold():
                        return col
                except Exception:
                    continue
            return None

        # Precompute fixed-suffixed columns present in the saved file
        fixed_excel_cols = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed')]

        # Detect flag-like columns: those with an underscore and numeric-like values (0/0.5/1)
        flag_candidates = []
        for col in df.columns:
            if '_' not in str(col):
                continue
            try:
                nums = pd.to_numeric(df[col], errors='coerce').dropna().unique()
                # consider as flag-like when unique numeric values are subset of {0,0.5,1} (allow floats)
                allowed = set([0.0, 0.5, 1.0])
                if len(nums) == 0:
                    continue
                if set([float(x) for x in nums]) <= allowed:
                    flag_candidates.append(col)
            except Exception:
                continue

        # Group flag columns by prefix (text before first underscore)
        flag_groups = {}
        for col in flag_candidates:
            prefix, _, suffix = col.partition('_')
            flag_groups.setdefault(prefix, []).append((col, suffix))


        # Candidate primary fields and their Excel candidate names. Build `desired` dynamically
        # so we only include fields that actually have data (flags, _fixed or raw columns).
        candidate_fields = [
            ('Therapy', 'Therapy area'),
            ('Indication', 'Indication'),
            ('Route of Administration', 'Route of Administration'),
            ('Launch date', 'Launch date'),
            ("USA Net sales", "USA Net sales by Brand  (recent FY'24)"),
            ("WW Net sales", "WW Net sales by Brand  (recent FY'24)")
        ]

        # keep the full set of candidate primary fields (including Launch and Sales)

        desired = {}
        for disp_name, excel_name in candidate_fields:
            has_flag = False
            for prefix in flag_groups.keys():
                p = str(prefix).strip().lower()
                if p == disp_name.strip().lower() or (excel_name and p in str(excel_name).lower()):
                    has_flag = True
                    break

            has_fixed = any((isinstance(c, str) and c.strip().lower().endswith('_fixed') and disp_name.strip().lower() in c.strip().lower()) for c in df.columns)

            has_raw = False
            if excel_name:
                for col in df.columns:
                    try:
                        if isinstance(col, str) and excel_name.strip().lower() in col.strip().lower():
                            has_raw = True
                            break
                    except Exception:
                        continue

            if has_flag or has_fixed or has_raw:
                desired[disp_name] = excel_name
                p = str(prefix).strip().lower()
                if p == disp_name.strip().lower() or (excel_name and p in str(excel_name).lower()):
                    has_flag = True
                    break

            # include if a fixed-suffixed column exists
            has_fixed = any((isinstance(c, str) and c.strip().lower().endswith('_fixed') and disp_name.strip().lower() in c.strip().lower()) for c in df.columns)

            # include if a raw column exists (best-effort match)
            has_raw = False
            if excel_name:
                for col in df.columns:
                    try:
                        if isinstance(col, str) and excel_name.strip().lower() in col.strip().lower():
                            has_raw = True
                            break
                    except Exception:
                        continue

            # For Launch and Sales fields, do not rely on flag aggregation — require fixed or raw
            if re.search(r'\blaunch\b|\bsales\b', disp_name, re.IGNORECASE):
                if has_fixed or has_raw:
                    desired[disp_name] = excel_name
            else:
                # For other fields include if any representation exists
                if has_flag or has_fixed or has_raw:
                    desired[disp_name] = excel_name

        display_df = pd.DataFrame(index=df.index)
        used_prefixes = set()

        # Helper to match a flag group for a desired field
        def match_flag_group_for(desired_name, excel_name):
            # Use casefold for more robust, Unicode-aware case-insensitive matching
            t1 = (desired_name or '').strip().casefold()
            t2 = (excel_name or '').strip().casefold()
            for prefix in flag_groups.keys():
                p = str(prefix or '').strip().casefold()
                if p == t1 or p == t2 or p in t2 or t2 in p or p in t1 or t1 in p:
                    return prefix
            return None

        # First, for each desired primary field, prefer flag-derived values if a matching flag group exists
        for disp_name, excel_name in desired.items():
            matched_prefix = match_flag_group_for(disp_name, excel_name)
            # Fallback: if no matched prefix found for Sales/Date/Launch fields, try heuristics to find a related flag group
            if not matched_prefix and re.search(r'\b(sales|date|launch)\b', str(disp_name), re.IGNORECASE):
                t_excel = (excel_name or '').strip().casefold()
                for prefix in flag_groups.keys():
                    p_cf = str(prefix or '').strip().casefold()
                    if any(k in p_cf for k in ('sales', 'usa', 'date', 'launch')) or (t_excel and (t_excel in p_cf or p_cf in t_excel)):
                        matched_prefix = prefix
                        break
            if matched_prefix and matched_prefix in flag_groups:
                cols_and_suffixes = flag_groups[matched_prefix]
                cols_only = [c for c, s in cols_and_suffixes]
                flags_df = df[cols_only].fillna(0)
                try:
                    flags_num = flags_df.apply(pd.to_numeric, errors='coerce').fillna(0)
                except Exception:
                    flags_num = flags_df

                # Determine whether this matched flag group should be treated as a "value" (date/sales/launch)
                is_value_type = False
                if re.search(r'\b(launch|sales|date)\b', str(disp_name), re.IGNORECASE):
                    is_value_type = True
                if not is_value_type and matched_prefix:
                    try:
                        if re.search(r'\b(launch|sales|date)\b', str(matched_prefix), re.IGNORECASE):
                            is_value_type = True
                    except Exception:
                        pass

                # Special-case: for Launch/Date/Sales-like fields, show the raw/_fixed value when any flag==1, otherwise '-'
                if is_value_type:
                    # find raw or fixed candidate for value
                    raw_candidate = find_best_column(df.columns, excel_name) if excel_name else None
                    fixed_candidate = None
                    if not raw_candidate:
                        # try to locate a *_fixed column matching the display name
                        possible_fixed = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed') and disp_name.strip().lower() in c.strip().lower()]
                        fixed_candidate = possible_fixed[0] if possible_fixed else None

                    value_series = None
                    if raw_candidate and raw_candidate in df.columns:
                        value_series = df[raw_candidate]
                    elif fixed_candidate and fixed_candidate in df.columns:
                        value_series = df[fixed_candidate]
                    else:
                        value_series = pd.Series([None] * len(df), index=df.index)

                    derived_vals = []
                    for idx, row in flags_num.iterrows():
                        try:
                            mv = row.max()
                        except Exception:
                            mv = 0
                        # Show value only when the flag equals 1.0 (explicit selection)
                        if pd.isna(mv) or float(mv) != 1.0:
                            derived_vals.append('-')
                        else:
                            v = value_series.get(idx, None)
                            if pd.isna(v) or v is None:
                                derived_vals.append('-')
                            else:
                                derived_vals.append(str(v))

                    display_df[disp_name] = derived_vals
                    used_prefixes.add(matched_prefix)
                    prefix_to_display.setdefault(matched_prefix, []).append(disp_name)
                else:
                    # Default behavior: aggregate suffix labels for the matching flag group
                    derived = []
                    for idx, row in flags_num.iterrows():
                        try:
                            mv = row.max()
                        except Exception:
                            mv = 0
                        if pd.isna(mv) or mv <= 0:
                            derived.append('-')
                        else:
                            matches = [s for (c, s) in cols_and_suffixes if float(row.get(c, 0)) == float(mv)]
                            if matches:
                                derived.append('; '.join(matches))
                            else:
                                derived.append('-')

                    display_df[disp_name] = derived
                    display_df[disp_name] = derived
                    used_prefixes.add(matched_prefix)
                    prefix_to_display.setdefault(matched_prefix, []).append(disp_name)
            else:
                # Only include the primary field if a fixed-suffixed column exists in the saved file
                # Try to find a matching fixed column (e.g., "Company_fixed")
                fixed_candidate = None
                if excel_name:
                    fixed_candidate = find_best_column(df.columns, f"{excel_name}_fixed")

                if fixed_candidate:
                    display_df[disp_name] = df[fixed_candidate].fillna('')
                    used_prefixes.add(fixed_candidate)
                else:
                    # If a raw (non-_fixed) excel column exists for this field, include its exact values
                    raw_candidate = find_best_column(df.columns, excel_name) if excel_name else None
                    if raw_candidate:
                        display_df[disp_name] = df[raw_candidate].fillna('')
                        used_prefixes.add(raw_candidate)
                    else:
                        # leave out if neither fixed nor raw column exist
                        pass

        # For all other flag groups not used for primary fields, aggregate into columns
        for prefix, cols_and_suffixes in flag_groups.items():
            if prefix in used_prefixes:
                continue
            cols_only = [c for c, s in cols_and_suffixes]
            flags_df = df[cols_only].fillna(0)
            try:
                flags_num = flags_df.apply(pd.to_numeric, errors='coerce').fillna(0)
            except Exception:
                flags_num = flags_df

            derived = []
            for idx, row in flags_num.iterrows():
                try:
                    mv = row.max()
                except Exception:
                    mv = 0
                if pd.isna(mv) or mv <= 0:
                    derived.append('-')
                else:
                    matches = [s for (c, s) in cols_and_suffixes if float(row.get(c, 0)) == float(mv)]
                    if matches:
                        derived.append('; '.join(matches))
                    else:
                        derived.append('-')

            # Always include an aggregated column for the flag prefix so the saved/show
            # view shows every flag-derived prefix column.
            display_df[prefix] = derived
            # record mapping so prefix_to_display includes prefix itself
            prefix_to_display.setdefault(prefix, []).append(prefix)
            prefix_to_display.setdefault(prefix, []).append(prefix)

        # If the saved dataframe contains a weighted average / weighted avg rank column, include it
        # Prefer to preserve an exact 'weighted_average_rank' column name (case-insensitive).
        exact_rank_col = None
        try:
            exact_rank_col = next((c for c in df.columns if isinstance(c, str) and c.strip().casefold() == 'weighted_average_rank'), None)
        except Exception:
            exact_rank_col = None

        rank_col_name = None
        if exact_rank_col:
            # copy exact column name through to display_df
            try:
                display_df[exact_rank_col] = df[exact_rank_col].fillna('').astype(str)
            except Exception:
                display_df[exact_rank_col] = df.get(exact_rank_col, pd.Series([''] * len(df))).astype(str)
            rank_col_name = exact_rank_col
        else:
            # Detect more robustly by searching for column names that contain both 'weighted' and 'rank'
            for col in df.columns:
                try:
                    cname = str(col).casefold()
                except Exception:
                    continue
                if 'weighted' in cname and 'rank' in cname:
                    rank_col_name = col
                    break

            if rank_col_name:
                try:
                    display_df['Weighted Avg Rank'] = df[rank_col_name].fillna('').astype(str)
                except Exception:
                    display_df['Weighted Avg Rank'] = df.get(rank_col_name, pd.Series([''] * len(df))).astype(str)

        # Launch and Sales fields handled above: values are masked by their flag groups (show value when flag==1 else '-')

        # Convert display_df to strings and prepare for template
        display_df = display_df.fillna('').astype(str)
        cols = list(display_df.columns)

        # Identify fixed columns from the original saved DataFrame (columns that end with '_fixed')
        fixed_excel_cols = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed')]
        fixed_display_cols = []
        for fx in fixed_excel_cols:
            # strip suffix and try to match to display_df columns
            base = fx[:-6]  # remove '_fixed'
            # find matching display header
            match = None
            for disp in cols:
                if disp.strip().lower() == base.strip().lower() or base.strip().lower() in disp.strip().lower() or disp.strip().lower() in base.strip().lower():
                    match = disp
                    break
            if match:
                fixed_display_cols.append(match)
            else:
                # keep base for reporting but it won't be in cols
                fixed_display_cols.append(base)

        # Flag-only columns are prefixes we aggregated into display_df
        flag_only_cols = []
        for prefix in flag_groups.keys():
            # prefer the actual prefix column if present
            if prefix in cols:
                flag_only_cols.append(prefix)
                continue
            # include any display column names that were derived from this prefix
            disp_names = prefix_to_display.get(prefix, [])
            for dn in disp_names:
                if dn in cols and dn not in flag_only_cols:
                    flag_only_cols.append(dn)
            # fallback to title-cased prefix
            title_pref = prefix
            if title_pref in cols and title_pref not in flag_only_cols:
                flag_only_cols.append(title_pref)

        # Restrict displayed columns to only fixed_display_cols and flag-derived prefixes
        allowed = [c for c in cols if (c in fixed_display_cols) or (c in flag_only_cols)]
        # Always include Weighted Avg Rank (or exact 'weighted_average_rank') if present
        # prefer the exact column name if the saved file provided it
        try:
            if 'Weighted Avg Rank' in cols and 'Weighted Avg Rank' not in allowed:
                allowed.append('Weighted Avg Rank')
        except Exception:
            pass
        try:
            if 'exact_rank_col' in locals() and exact_rank_col and exact_rank_col in cols and exact_rank_col not in allowed:
                allowed.append(exact_rank_col)
        except Exception:
            pass
        if not allowed:
            # Fallback: show all if nothing matched
            allowed = cols

        display_df = display_df[allowed]
        cols = list(display_df.columns)
        rows = display_df.to_dict(orient='records')

        # Identify fixed columns from the original saved DataFrame (columns that end with '_fixed')
        fixed_excel_cols = [c for c in df.columns if isinstance(c, str) and c.lower().endswith('_fixed')]
        fixed_display_cols = []
        for fx in fixed_excel_cols:
            # strip suffix and try to match to display_df columns
            base = fx[:-6]  # remove '_fixed'
            # find matching display header
            match = None
            for disp in cols:
                if disp.strip().lower() == base.strip().lower() or base.strip().lower() in disp.strip().lower() or disp.strip().lower() in base.strip().lower():
                    match = disp
                    break
            if match:
                fixed_display_cols.append(match)
            else:
                fixed_display_cols.append(base)

        # Flag-only columns are prefixes we aggregated into display_df
        flag_only_cols = []
        for prefix in flag_groups.keys():
            # If this prefix was used as a primary field (used_prefixes), it's still flag-derived but
            # we want to show those too — include all prefixes that appear in display_df
            if prefix in cols:
                flag_only_cols.append(prefix)
            else:
                # sometimes prefix names may be title-cased in display_df
                title_pref = prefix
                if title_pref in cols:
                    flag_only_cols.append(title_pref)

        # Determine weighted rank column name present in the table (prefer exact 'weighted_average_rank')
        weighted_rank_column = None
        if 'exact_rank_col' in locals() and exact_rank_col and exact_rank_col in cols:
            weighted_rank_column = exact_rank_col
        elif 'Weighted Avg Rank' in cols:
            weighted_rank_column = 'Weighted Avg Rank'

        return render_template('result.html', table_columns=cols, table_rows=rows, filename=filename,
                               fixed_columns=fixed_display_cols, flag_only_columns=flag_only_cols,
                               weighted_rank_column=weighted_rank_column)
    except Exception as e:
        print(f"Error rendering result file {filename}: {e}")
        return render_template('result.html', table_columns=None, table_rows=None)


@app.route('/saved/show/<path:filename>')
def show_saved_file(filename):
    """Compatibility route: show saved file under /saved/show/<filename>
    Delegates to the existing view_result_file rendering logic so the same
    table is displayed but under a /saved/... URL as requested.
    """
    return view_result_file(filename)


@app.route('/saved/export-m-columns', methods=['POST'])
def export_m_columns():
    """Export selected rows' columns that match pattern M<number> as an XLSX file.

    Expects JSON: { "filename": "...xlsx", "indices": [0,1,2] }
    The indices are 0-based row positions relative to the first max_rows rows of the saved file.
    """
    try:
        payload = request.get_json() or {}
        filename = payload.get('filename')
        indices = payload.get('indices', [])

        if not filename or not isinstance(indices, list) or len(indices) == 0:
            return jsonify({'error': 'filename and non-empty indices required'}), 400

        base_dir = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.join(base_dir, '..', 'saved_output')
        file_path = os.path.join(output_dir, filename)
        if not os.path.exists(file_path):
            return jsonify({'error': 'file not found'}), 404

        # Read same sheet logic as view_result_file
        try:
            df = pd.read_excel(file_path, sheet_name='Filtered Results')
        except Exception:
            df = pd.read_excel(file_path, sheet_name=0)

        # Limit to first N rows consistent with result view
        max_rows = 2000
        if len(df) > max_rows:
            df = df.head(max_rows)

        # Find M-prefixed columns like M1, M100, etc. Match ^M\d+$ (case-insensitive)
        m_cols = [c for c in df.columns if isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE)]

        if not m_cols:
            return jsonify({'error': 'no M-columns found in file'}), 400

        # Ensure indices are valid integers and within range
        valid_indices = []
        for i in indices:
            try:
                ii = int(i)
                if 0 <= ii < len(df):
                    valid_indices.append(ii)
            except Exception:
                continue

        if not valid_indices:
            return jsonify({'error': 'no valid indices provided'}), 400

        sel = df.iloc[valid_indices][m_cols]

        # Format M-columns to 5 decimal places for consistency
        def format_m_value(x):
            try:
                if pd.isna(x):
                    return ''
                v = float(x)
                return f"{v:.5f}"
            except Exception:
                # fallback to string
                return str(x) if not pd.isna(x) else ''

        sel = sel.applymap(format_m_value)

        # Write to BytesIO as xlsx
        output = io.BytesIO()
        try:
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                sel.to_excel(writer, index=False, sheet_name='M Columns')
            output.seek(0)
        except Exception:
            # fallback to csv if engine not available
            output = io.BytesIO()
            sel.to_csv(output, index=False)
            output.seek(0)
            return send_file(output, as_attachment=True, download_name=f"selected_m_columns_{filename}.csv", mimetype='text/csv')

        return send_file(output, as_attachment=True, download_name=f"selected_m_columns_{filename}", mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        print('Error in export_m_columns:', e)
        return jsonify({'error': str(e)}), 500


@app.route('/result/m-view', methods=['POST'])
def result_m_view():
    """Render a view of only M-prefixed columns for selected row indices.

    Expects either form data or JSON with:
      - filename: name of saved xlsx under saved_output
      - indices: comma-separated string (form) or list of ints (json)
    Returns: rendered `result.html` with `table_columns` being M-columns
    and `table_rows` the selected rows (as list of records).
    """
    try:
        # Support JSON or form submissions
        if request.is_json:
            payload = request.get_json() or {}
            filename = payload.get('filename')
            indices = payload.get('indices', [])
        else:
            filename = request.form.get('filename')
            indices_raw = request.form.get('indices', '')
            if isinstance(indices_raw, str) and indices_raw.strip():
                # accept comma separated indices
                indices = [int(x) for x in re.split(r'[\s,;]+', indices_raw.strip()) if re.match(r'^\d+$', x)]
            else:
                indices = []

        if not filename or not indices:
            return render_template('result.html', table_columns=None, table_rows=None)

        base_dir = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.join(base_dir, '..', 'saved_output')
        file_path = os.path.join(output_dir, filename)
        if not os.path.exists(file_path):
            return render_template('result.html', table_columns=None, table_rows=None)

        # Read same sheet logic as other view functions
        try:
            df = pd.read_excel(file_path, sheet_name='Filtered Results')
        except Exception:
            df = pd.read_excel(file_path, sheet_name=0)

        # Limit rows consistent with the result view
        max_rows = 2000
        if len(df) > max_rows:
            df = df.head(max_rows)

        # Find M-prefixed columns like M1, M100, etc. Match ^M\d+$ (case-insensitive)
        m_cols = [c for c in df.columns if isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE)]

        if not m_cols:
            return render_template('result.html', table_columns=None, table_rows=None)

        # Use centralized helper to build the display/context columns so m-view matches saved view
        try:
            display_df, fixed_display_cols, flag_only_cols, weighted_rank_column = build_display_info_from_df(df)
        except Exception:
            # Fallback: minimal display_df if helper fails
            display_df = pd.DataFrame(index=df.index)
            fixed_display_cols = []
            flag_only_cols = []
            weighted_rank_column = None

        # Validate and clamp indices
        valid_indices = []
        for i in indices:
            try:
                ii = int(i)
                if 0 <= ii < len(df):
                    valid_indices.append(ii)
            except Exception:
                continue

        if not valid_indices:
            return render_template('result.html', table_columns=None, table_rows=None)

        # Select M columns for the requested positions (positional index)
        sel_m = df.iloc[valid_indices][m_cols]

        # Format M-columns to 5 decimal places for display
        def format_m_value(x):
            try:
                if pd.isna(x):
                    return ''
                v = float(x)
                return f"{v:.5f}"
            except Exception:
                return str(x) if not pd.isna(x) else ''

        sel_m = sel_m.applymap(format_m_value).reset_index(drop=True)

        # Select corresponding aggregated display columns using positional indexing
        display_selected = display_df.iloc[valid_indices].fillna('').astype(str).reset_index(drop=True)

        # Combine display columns (context) with M columns (selected) side-by-side
        combined = pd.concat([display_selected, sel_m], axis=1)
        combined_cols = list(combined.columns)
        rows = combined.to_dict(orient='records')

        # Pass back the original indices string so the template/JS can trigger exports of the whole view
        indices_str = ','.join(str(i) for i in valid_indices)
        # Ensure `weighted_rank_column` (returned by helper) is present in combined columns;
        # fall back to 'Weighted Avg Rank' where appropriate.
        if weighted_rank_column and weighted_rank_column in combined_cols:
            # keep as-is
            pass
        elif 'Weighted Avg Rank' in combined_cols:
            weighted_rank_column = 'Weighted Avg Rank'
        else:
            weighted_rank_column = None

        return render_template('result.html', table_columns=combined_cols, table_rows=rows, filename=filename,
                       fixed_columns=fixed_display_cols, flag_only_columns=flag_only_cols,
                       m_view_indices=indices_str, weighted_rank_column=weighted_rank_column)
    except Exception as e:
        print('Error in result_m_view:', e)
        return render_template('result.html', table_columns=None, table_rows=None)


@app.route('/analog')
def analog():
    return render_template('analog.html')


@app.route('/result/export-view', methods=['POST'])
def export_result_view():
    """Export the combined view (display/context columns + M* columns) for given indices.

    Expects JSON: { filename: '...', indices: [0,1,2] }
    Returns: XLSX file containing the combined table for those indices.
    """
    try:
        payload = request.get_json() or {}
        filename = payload.get('filename')
        indices = payload.get('indices', [])

        if not filename or not isinstance(indices, list) or len(indices) == 0:
            return jsonify({'error': 'filename and non-empty indices required'}), 400

        base_dir = os.path.dirname(os.path.abspath(__file__))
        output_dir = os.path.join(base_dir, '..', 'saved_output')
        file_path = os.path.join(output_dir, filename)
        if not os.path.exists(file_path):
            return jsonify({'error': 'file not found'}), 404

        # Read the saved sheet
        try:
            df = pd.read_excel(file_path, sheet_name='Filtered Results')
        except Exception:
            df = pd.read_excel(file_path, sheet_name=0)

        max_rows = 2000
        if len(df) > max_rows:
            df = df.head(max_rows)

        # Detect M columns
        m_cols = [c for c in df.columns if isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE)]
        # Build display/context columns using centralized helper so exported view matches on-screen
        try:
            display_df, fixed_display_cols, flag_only_cols, weighted_rank_column = build_display_info_from_df(df)
        except Exception:
            display_df = pd.DataFrame(index=df.index)
            fixed_display_cols = []
            flag_only_cols = []
            weighted_rank_column = None

        # Validate indices
        valid_indices = []
        for i in indices:
            try:
                ii = int(i)
                if 0 <= ii < len(df):
                    valid_indices.append(ii)
            except Exception:
                continue

        if not valid_indices:
            return jsonify({'error': 'no valid indices provided'}), 400

        # Determine visible columns requested by client (optional):
        visible_columns = payload.get('visible_columns') if isinstance(payload, dict) else None

        # Build combined dataframe for valid indices
        # For M columns: if client requested a subset, use only those M columns; otherwise use all detected m_cols
        if visible_columns and isinstance(visible_columns, list):
            vis_m_cols = [c for c in visible_columns if isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE) and c in df.columns]
            sel_m = df.iloc[valid_indices][vis_m_cols] if vis_m_cols else pd.DataFrame(index=valid_indices)
        else:
            sel_m = df.iloc[valid_indices][m_cols] if m_cols else pd.DataFrame(index=valid_indices)

        # Format M columns to 5 decimals
        def format_m_val(x):
            try:
                if pd.isna(x):
                    return ''
                return float(x)
            except Exception:
                return x

        if not sel_m.empty:
            # convert to numeric where possible and round
            for c in sel_m.columns:
                try:
                    sel_m[c] = pd.to_numeric(sel_m[c], errors='coerce').round(5)
                except Exception:
                    pass

        # For display columns: if client sent `visible_columns`, preserve that ordering and subset
        if visible_columns and isinstance(visible_columns, list):
            # non-M visible columns in requested order
            requested_display_cols = [c for c in visible_columns if not (isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE))]
            # intersect with actual display_df columns
            chosen_display_cols = [c for c in requested_display_cols if c in display_df.columns]
            if not chosen_display_cols:
                display_selected = display_df.iloc[valid_indices].fillna('').astype(str).reset_index(drop=True)
            else:
                display_selected = display_df.iloc[valid_indices].fillna('').astype(str).reset_index(drop=True)[chosen_display_cols]
        else:
            display_selected = display_df.iloc[valid_indices].fillna('').astype(str).reset_index(drop=True)

        sel_m = sel_m.fillna('').reset_index(drop=True)

        combined = pd.concat([display_selected, sel_m], axis=1)

        # Write combined to BytesIO as xlsx
        output = io.BytesIO()
        try:
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                combined.to_excel(writer, index=False, sheet_name='View Export')
            output.seek(0)
        except Exception:
            output = io.BytesIO()
            combined.to_csv(output, index=False)
            output.seek(0)
            return send_file(output, as_attachment=True, download_name=f"view_export_{filename}.csv", mimetype='text/csv')

        return send_file(output, as_attachment=True, download_name=f"view_export_{filename}", mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    except Exception as e:
        print('Error in export_result_view:', e)
        return jsonify({'error': str(e)}), 500


@app.route('/debug/display-columns')
def debug_display_columns():
    """Temporary debug route: return display columns and combined m-view columns for a saved file.

    Query params:
      - filename: saved file name in `saved_output`
      - indices: optional comma-separated indices to simulate m-view (e.g. 0,2,5)
    """
    filename = request.args.get('filename')
    indices_raw = request.args.get('indices', '')
    if not filename:
        return jsonify({'error': 'filename required'}), 400

    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(base_dir, '..', 'saved_output')
    file_path = os.path.join(output_dir, filename)
    if not os.path.exists(file_path):
        return jsonify({'error': 'file not found'}), 404

    try:
        try:
            df = pd.read_excel(file_path, sheet_name='Filtered Results')
        except Exception:
            df = pd.read_excel(file_path, sheet_name=0)

        max_rows = 2000
        if len(df) > max_rows:
            df = df.head(max_rows)

        # build display info via helper
        display_df, fixed_display_cols, flag_only_cols, weighted_rank_column = build_display_info_from_df(df)

        # parse indices
        indices = []
        if indices_raw and isinstance(indices_raw, str):
            for p in re.split(r'[\s,;]+', indices_raw.strip()):
                if p.isdigit():
                    indices.append(int(p))

        # find M cols
        m_cols = [c for c in df.columns if isinstance(c, str) and re.match(r'^M\d+$', c.strip(), re.IGNORECASE)]

        combined_cols = None
        sample_rows = None
        if indices:
            # select and combine
            sel_m = df.iloc[indices][m_cols] if m_cols else pd.DataFrame(index=indices)
            def fmt(x):
                try:
                    if pd.isna(x):
                        return ''
                    return float(x)
                except Exception:
                    return x
            sel_m = sel_m.applymap(fmt).reset_index(drop=True)
            display_selected = display_df.iloc[indices].fillna('').astype(str).reset_index(drop=True)
            combined = pd.concat([display_selected, sel_m], axis=1)
            combined_cols = list(combined.columns)
            sample_rows = combined.head(5).to_dict(orient='records')

        result = {
            'display_columns': list(display_df.columns),
            'fixed_display_columns': fixed_display_cols,
            'flag_only_columns': flag_only_cols,
            'weighted_rank_column': weighted_rank_column,
            'm_columns_in_file': m_cols,
            'combined_columns_for_indices': combined_cols,
            'sample_rows': sample_rows
        }
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/analog/loe')
def loe():
    # Criteria page for LOE
    criteria = [
        'Technical complexity',
        'Data availability',
        'Integration effort',
        'Estimated hours',
    ]
    return render_template('loe.html', criteria=criteria, show_reset_button=True)


@app.route('/api/loe', methods=['POST'])
def submit_loe():
    """API endpoint to submit LOE criteria and get estimation"""
    try:
        # Validate request using Pydantic model
        loe_request = LOECriteriaRequest(**request.json)
        
        # TODO: Implement actual LOE calculation logic
        estimated_hours = loe_request.estimated_hours or 100.0
        
        response = LOEResponse(
            request_id=str(uuid.uuid4()),
            project_name=loe_request.project_name,
            estimated_hours=estimated_hours,
            confidence_level=0.75,
            similar_analogs=loe_request.similar_projects or [],
            recommendations=[
                "Consider breaking down into smaller phases",
                "Review similar projects for insights"
            ]
        )
        
        return jsonify(response.model_dump()), 200
        
    except ValidationError as e:
        return jsonify({"error": "Validation failed", "details": e.errors()}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/analog/launch')
def launch():
    # Criteria page for Launch (two options example)
    options = ['Soft Launch', 'Full Launch']
    
    # Define numerical and date columns
    numerical_columns = {
        'size_of_market_25_clarivate',
        'size_of_market_25_forecast',
        'pct_pats_approved_biomarker',
        'pct_25_mkt_generics',
        'commercial_payer_mix',
        'medicare_payer_mix',
        'medicaid_payer_mix',
        'others_payer_mix',
        'efficacy_ranking',
        'safety_ranking',
        'usa_net_sales_fy24',
        'ww_net_sales_fy24',
        'indirect_competitors'
    }
    
    date_columns = {
        'launch_date'
    }
    
    # Build criteria list from whitelist with display names
    ordered_criteria = []
    for criterion_name in ALLOWED_CRITERIA:
        is_numerical = criterion_name in numerical_columns
        is_date = criterion_name in date_columns
        ordered_criteria.append({
            'name': criterion_name,
            'display_name': CRITERIA_DISPLAY_NAMES.get(criterion_name, criterion_name.replace('_', ' ').title()),
            'excel_column': CRITERIA_DISPLAY_NAMES.get(criterion_name, criterion_name.replace('_', ' ').title()),
            'is_numerical': is_numerical,
            'is_date': is_date,
            'input_type': 'number' if (is_numerical or is_date) else 'dropdown'
        })
    
    return render_template('launch.html', options=options, criteria=ordered_criteria, show_reset_button=True)


@app.route('/api/launch', methods=['POST'])
def submit_launch():
    """API endpoint to submit Launch criteria and get readiness assessment"""
    try:
        data = request.json
        
        # Check if this is the new criteria selection format
        if 'selected_criteria' in data and 'criteria_values' in data and 'weightages' in data:
            # New format: criteria selection with weightages
            selected_criteria = data.get('selected_criteria', {})
            criteria_values = data.get('criteria_values', {})
            weightages = data.get('weightages', {})
            # Optional thresholds sent from frontend for sales-like criteria
            thresholds = data.get('thresholds', {}) or {}
            
            # Load launch data
            base_dir = os.path.dirname(os.path.abspath(__file__))
            excel_path = os.path.join(base_dir, 'data', 'launch', 'Analog Launch Library repository.xlsx')
            
            if not os.path.exists(excel_path):
                return jsonify({"error": f"Excel file not found at {excel_path}"}), 404
            
            df = pd.read_excel(excel_path, sheet_name='Summary', header=2, usecols='B:ZZ')
            
            # Trim whitespace from all string columns
            for col in df.columns:
                if df[col].dtype == 'object':
                    df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)
            
            total_count = len(df)
            
            # Column mapping from snake_case to Excel columns
            column_mapping = {
                'therapy_area': 'Therapy area',
                'indication': 'Indication',
                'brand': 'Brand',
                'company': 'Company ',
                'regimen': 'Regimen',
                'size_of_market_25_clarivate': "Size of market in '25 (in terms of no of pats)\nSource : Clarivate report",
                'size_of_market_25_forecast': "Size of mkt in '25 from forecast model",
                'pct_pats_approved_biomarker': '% of pats approved for biomarker',
                'molecule': 'Molecule',
                'molecule_type': 'Small molecule/biologics',
                'pct_25_mkt_generics': "% of '25 mkt being treated  w generics",
                'direct_competitors': 'Direct competitors (within MOA during launch)',
                'indirect_competitors': 'Indirect competitors',
                'mechanism_of_action': 'Mechanism of action',
                'route_of_administration': 'Route of Administration',
                'launch_date': 'Launch date',
                'line': 'Line',
                'biomarker_sub_segment': 'Biomarker/Sub segment',
                'trial': 'Trial',
                'warnings_bb': 'Warnings (BB)',
                'rems_or_similar': 'REMS or similar regulatory control',
                'new_patient_share_data_available': 'New patient share data available since launch (Y/N)',
                'data_source': 'Source : APLD/Chart Audit/MR/FC',
                'commercial_payer_mix': 'Commercial_payer_mix',
                'medicare_payer_mix': 'Medicare_payer_mix',
                'medicaid_payer_mix': 'Medicaid_payer_mix',
                'others_payer_mix': 'Others_payer_mix',
                'access_restrictions_jun23': "Access restrictions-Jun'23",
                'access_restrictions_dec23': "Access restrictions-Dec'23",
                'access_restrictions_jun24': "Access restrictions-Jun'24",
                'access_restrictions_dec24': "Access restrictions-Dec'24",
                'access_restrictions_jun25': "Access restrictions-Jun'25",
                'dosing_frequency': 'Dosing frequency',
                'duration': 'Duration (no of cycles/until progression)',
                'dosing_strength': 'Dosing strength',
                'dosing': 'Dosing',
                'efficacy_safety': 'Efficacy/safety',
                'efficacy_ranking': 'Efficacy Ranking',
                'safety_ranking': 'Safety Ranking',
                'usa_net_sales_fy24': "USA Net sales by Brand  (recent FY'24)",
                'ww_net_sales_fy24': "WW Net sales by Brand  (recent FY'24)",
            }
            
            # Apply filters based on selected criteria
            filtered_df = df.copy()
            applied_filters = {}

            # Helper to parse comparison strings in several formats:
            # Examples supported: '>=:5000', '>=5000', '>= 5000', '> :2020-01-01', '= : 100'
            def parse_comparison(val):
                if not isinstance(val, str):
                    return None
                m = re.match(r"^\s*(>=|<=|>|<|=)\s*:?\s*(.+)$", val)
                if m:
                    op = m.group(1)
                    v = m.group(2).strip()
                    return op, v
                return None

            # Helper to normalize numeric strings: remove commas/currency, handle k/m/b suffixes, handle percent
            def normalize_numeric_string(s):
                if not isinstance(s, str):
                    return float(s)
                s2 = s.strip().lower()
                # remove common currency symbols and whitespace
                s2 = re.sub(r'[\$,£€,]', '', s2)
                # handle percent
                is_percent = False
                if s2.endswith('%'):
                    is_percent = True
                    s2 = s2[:-1]
                # handle multipliers k, m, b
                multiplier = 1.0
                m = re.match(r'^([-+]?[0-9]*\.?[0-9]+)\s*([kmb])?$', s2)
                if m:
                    num = float(m.group(1))
                    suf = m.group(2)
                    if suf == 'k':
                        multiplier = 1e3
                    elif suf == 'm':
                        multiplier = 1e6
                    elif suf == 'b':
                        multiplier = 1e9
                    value = num * multiplier
                    if is_percent:
                        # convert percent to absolute (e.g., 50% -> 50.0)
                        return value
                    return value

                # fallback: remove commas then try float
                s3 = s2.replace(',', '')
                try:
                    value = float(s3)
                    return value
                except Exception:
                    raise

            # Helper to detect numeric-like strings (including k/m/b and percent)
            def is_numeric_like(s):
                if not isinstance(s, str):
                    return True
                s2 = s.strip().lower()
                # allow digits, commas, decimal, optional suffix k/m/b, optional percent, optional currency
                return re.match(r'^[\$£€]?\s*[-+]?[0-9,]*\.?[0-9]+\s*[kmb]?\s*%?$', s2) is not None
            
            for criterion_name, values in criteria_values.items():
                # Only apply filters for criteria explicitly marked as 'Fixed' in weightages
                weightage_for_crit = weightages.get(criterion_name)
                if weightage_for_crit != 'Fixed':
                    # Skip applying this criterion as a filter (will be handled as flag/weightage later)
                    continue

                if criterion_name in selected_criteria and selected_criteria[criterion_name]:
                    excel_column = column_mapping.get(criterion_name)
                    
                    if excel_column and excel_column in filtered_df.columns:
                        # Check if this is a numerical/date comparison using tolerant parsing
                        comp = parse_comparison(values)
                        if comp:
                            operator, value_str = comp
                            try:
                                # Try to convert to number (support 5,000, $5k, 50%, etc.)
                                value = normalize_numeric_string(value_str)

                                # Apply comparison filter
                                if operator == '>':
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') > value]
                                elif operator == '<':
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') < value]
                                elif operator == '>=':
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') >= value]
                                elif operator == '<=':
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') <= value]
                                elif operator == '=':
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') == value]

                                applied_filters[criterion_name] = f"{operator} {value}"
                            except (ValueError, TypeError):
                                # If conversion fails, treat as date comparison
                                try:
                                    value_date = pd.to_datetime(value_str)
                                    col_date = pd.to_datetime(filtered_df[excel_column], errors='coerce')

                                    if operator == '>':
                                        filtered_df = filtered_df[col_date > value_date]
                                    elif operator == '<':
                                        filtered_df = filtered_df[col_date < value_date]
                                    elif operator == '>=':
                                        filtered_df = filtered_df[col_date >= value_date]
                                    elif operator == '<=':
                                        filtered_df = filtered_df[col_date <= value_date]
                                    elif operator == '=':
                                        filtered_df = filtered_df[col_date == value_date]

                                    applied_filters[criterion_name] = f"{operator} {value_str}"
                                except Exception:
                                    pass
                        else:
                            # If no operator present but value looks numeric-like, treat as equality
                            if is_numeric_like(values):
                                try:
                                    value = normalize_numeric_string(values)
                                    filtered_df = filtered_df[pd.to_numeric(filtered_df[excel_column], errors='coerce') == value]
                                    applied_filters[criterion_name] = [values]
                                except Exception:
                                    # Not numeric, fall back to categorical handling below
                                    pass
                            else:
                                # Standard categorical filter (multi-select dropdown)
                                if isinstance(values, str):
                                    values_list = [v.strip() for v in values.split(',') if v.strip()]
                                else:
                                    values_list = values if isinstance(values, list) else [values]
                                
                                if values_list:
                                    filtered_df = filtered_df[filtered_df[excel_column].isin(values_list)]
                                    applied_filters[criterion_name] = values_list

                # Note: criteria-selection filtering on top of fixed-filtered data was previously
                # applied here. That behavior has been reverted so Criteria Selection will not
                # auto-filter the already filtered dataset. Selected criteria will continue to
                # be used for flag/weight generation later in the workflow.

            
                        
            
            filtered_count = len(filtered_df)
            
            # If no records match, return early without creating Excel or summary
            if filtered_count == 0:
                response = {
                    "request_id": str(uuid.uuid4()),
                    "selected_criteria_count": len(selected_criteria),
                    "total_count": total_count,
                    "filtered_count": 0,
                    "message": f"Showing criteria with filtered values based on 0 matching records (from {total_count} total)",
                    "no_results": True
                }
                return jsonify(response), 200
            
            # Add flag columns ONLY for criteria with numerical weightages (not "Fixed")
            flag_columns_added = []
            selected_criteria_with_weightages = {}
            
            for criterion_name, values in criteria_values.items():
                if criterion_name in selected_criteria and selected_criteria[criterion_name]:
                    # Only add flag columns if weightage is numerical (not "Fixed")
                    weightage = weightages.get(criterion_name)
                    if weightage == 'Fixed':
                        # Skip flag column creation for Fixed criteria
                        print(f"Skipping flag columns for {criterion_name} - weightage is Fixed")
                        continue
                    
                    # Add to selected criteria with weightages for display
                    if isinstance(weightage, (int, float)):
                        selected_criteria_with_weightages[criterion_name] = weightage
                    
                    excel_column = column_mapping.get(criterion_name)
                    
                    if excel_column and excel_column in df.columns:  # Use original df, not filtered_df
                        # If values contains a comparison (tolerant parsing), create a comparison flag
                        comp = parse_comparison(values)
                        if comp:
                            operator, value_str = comp
                            # Build a safe suffix for the column name
                            safe_val = value_str.replace(' ', '_').replace('/', '_').replace(':', '_').replace('.', '_')
                            op_str = operator.replace('>=', 'gte').replace('<=', 'lte').replace('>', 'gt').replace('<', 'lt').replace('=', 'eq')
                            flag_col_name = f"{excel_column.strip()}_{op_str}_{safe_val}"

                            # Try numeric comparison first
                            try:
                                num_value = normalize_numeric_string(value_str)
                                col_numeric = pd.to_numeric(filtered_df[excel_column], errors='coerce')

                                # If a threshold is provided for this criterion, produce a graded flag (0/0.5/1)
                                thr_pct = thresholds.get(criterion_name)
                                # Only treat threshold as present when it's non-empty (user entered a value)
                                if thr_pct is not None and str(thr_pct).strip() != '':
                                    try:
                                        thr = float(str(thr_pct).strip())
                                        thr = max(0.0, min(100.0, thr))
                                        lower_bound = num_value * (1.0 - thr / 100.0)

                                        # Compute graded flags: >= middle ->1, >= lower ->0.5, else 0
                                        graded = pd.Series(0.0, index=filtered_df.index)
                                        graded = graded.where(pd.notnull(col_numeric), 0.0)
                                        graded = graded.mask(col_numeric >= num_value, 1.0)
                                        graded = graded.mask((col_numeric >= lower_bound) & (col_numeric < num_value), 0.5)

                                        filtered_df[flag_col_name] = graded.fillna(0.0).astype(float)
                                        flag_columns_added.append({
                                            'criterion': criterion_name,
                                            'value': f"{operator}{value_str} (thr={thr})",
                                            'column': flag_col_name
                                        })
                                        print(f"Added graded numeric flag column: {flag_col_name} (thr={thr})")
                                    except Exception:
                                        # fallback to binary mask if threshold parsing fails
                                        pass

                                # If no threshold or threshold handling fell through, create binary mask per operator
                                if flag_col_name not in filtered_df.columns:
                                    if operator == '>':
                                        mask = col_numeric > num_value
                                    elif operator == '<':
                                        mask = col_numeric < num_value
                                    elif operator == '>=':
                                        mask = col_numeric >= num_value
                                    elif operator == '<=':
                                        mask = col_numeric <= num_value
                                    elif operator == '=':
                                        mask = col_numeric == num_value
                                    else:
                                        mask = pd.Series([False] * len(filtered_df))

                                    filtered_df[flag_col_name] = mask.fillna(False).astype(int)
                                    flag_columns_added.append({
                                        'criterion': criterion_name,
                                        'value': f"{operator}{value_str}",
                                        'column': flag_col_name
                                    })
                                    print(f"Added numeric/date comparison flag column: {flag_col_name}")
                            except (ValueError, TypeError):
                                # Not numeric; try date comparison
                                try:
                                    value_date = pd.to_datetime(value_str)
                                    col_date = pd.to_datetime(filtered_df[excel_column], errors='coerce')

                                    if operator == '>':
                                        mask = col_date > value_date
                                    elif operator == '<':
                                        mask = col_date < value_date
                                    elif operator == '>=':
                                        mask = col_date >= value_date
                                    elif operator == '<=':
                                        mask = col_date <= value_date
                                    elif operator == '=':
                                        mask = col_date == value_date
                                    else:
                                        mask = pd.Series([False] * len(filtered_df))

                                    filtered_df[flag_col_name] = mask.fillna(False).astype(int)
                                    flag_columns_added.append({
                                        'criterion': criterion_name,
                                        'value': f"{operator}{value_str}",
                                        'column': flag_col_name
                                    })
                                    print(f"Added numeric/date comparison flag column: {flag_col_name}")
                                except Exception:
                                    # Couldn't parse value; skip
                                    print(f"Could not parse comparison value for {criterion_name}: {values}")
                        else:
                            # If the value looks numeric-like (e.g., '5000', '5k'), create an equality numeric/date flag
                            if is_numeric_like(values):
                                safe_val = str(values).replace(' ', '_').replace('/', '_').replace(':', '_').replace('.', '_')
                                op_str = 'eq'
                                flag_col_name = f"{excel_column.strip()}_{op_str}_{safe_val}"
                                try:
                                    num_value = normalize_numeric_string(values)
                                    col_numeric = pd.to_numeric(filtered_df[excel_column], errors='coerce')

                                    thr_pct = thresholds.get(criterion_name)
                                    # Only treat threshold as present when it's non-empty (user entered a value)
                                    if thr_pct is not None and str(thr_pct).strip() != '':
                                        try:
                                            thr = float(str(thr_pct).strip())
                                            thr = max(0.0, min(100.0, thr))
                                            lower_bound = num_value * (1.0 - thr / 100.0)

                                            graded = pd.Series(0.0, index=filtered_df.index)
                                            graded = graded.where(pd.notnull(col_numeric), 0.0)
                                            graded = graded.mask(col_numeric >= num_value, 1.0)
                                            graded = graded.mask((col_numeric >= lower_bound) & (col_numeric < num_value), 0.5)

                                            filtered_df[flag_col_name] = graded.fillna(0.0).astype(float)
                                            flag_columns_added.append({
                                                'criterion': criterion_name,
                                                'value': f"={values} (thr={thr})",
                                                'column': flag_col_name
                                            })
                                            print(f"Added numeric equality graded flag column: {flag_col_name} (thr={thr})")
                                        except Exception:
                                            pass

                                    if flag_col_name not in filtered_df.columns:
                                        # fallback to binary equality
                                        mask = col_numeric == num_value
                                        filtered_df[flag_col_name] = mask.fillna(False).astype(int)
                                        flag_columns_added.append({
                                            'criterion': criterion_name,
                                            'value': f"={values}",
                                            'column': flag_col_name
                                        })
                                        print(f"Added numeric equality flag column: {flag_col_name}")
                                except Exception:
                                    # try date equality
                                    try:
                                        value_date = pd.to_datetime(values)
                                        col_date = pd.to_datetime(filtered_df[excel_column], errors='coerce')
                                        mask = col_date == value_date
                                        filtered_df[flag_col_name] = mask.fillna(False).astype(int)
                                        flag_columns_added.append({
                                            'criterion': criterion_name,
                                            'value': f"={values}",
                                            'column': flag_col_name
                                        })
                                        print(f"Added date equality flag column: {flag_col_name}")
                                    except Exception:
                                        print(f"Could not parse numeric/date value for flag: {values}")
                            else:
                                # Standard categorical dropdown flags
                                if isinstance(values, str):
                                    values_list = [v.strip() for v in values.split(',') if v.strip()]
                                else:
                                    values_list = values if isinstance(values, list) else [values]
                                
                                # For each selected value, create a flag column
                                for selected_value in values_list:
                                    # Create column name: "Company_BMS", "Company_Pfizer", etc.
                                    flag_col_name = f"{excel_column}_{selected_value}"
                                    
                                    # Add flag column: 1 if the row value contains the selected value (case-insensitive), 0 otherwise
                                    filtered_df[flag_col_name] = (
                                        filtered_df[excel_column].astype(str).str.strip()
                                        .str.contains(selected_value.strip(), case=False, na=False, regex=False)
                                    ).astype(int)
                                    flag_columns_added.append({
                                        'criterion': criterion_name,
                                        'value': selected_value,
                                        'column': flag_col_name
                                    })
                                    
                                    print(f"Added flag column: {flag_col_name}")
            
            # Add weightage columns to the filtered DataFrame ONLY for numerical weightages
            for criterion_name, weightage in weightages.items():
                # Only add weightage column if it's numerical (not "Fixed")
                if isinstance(weightage, (int, float)):
                    display_name = CRITERIA_DISPLAY_NAMES.get(criterion_name, criterion_name.replace('_', ' ').title())
                    weightage_col_name = f"{display_name} (Weightage %)"
                    filtered_df[weightage_col_name] = weightage

            # Compute weighted average column based on numeric weightages and the generated flags
            try:
                # Build mapping from criterion_name -> list of flag column names
                flag_map = {}
                for f in flag_columns_added:
                    crit = f.get('criterion')
                    col = f.get('column')
                    if crit and col:
                        flag_map.setdefault(crit, []).append(col)

                # Initialize weighted sum series
                weighted_sum = pd.Series(0.0, index=filtered_df.index)

                for criterion_name, weight in weightages.items():
                    if not isinstance(weight, (int, float)):
                        continue

                    cols = flag_map.get(criterion_name, [])
                    if cols:
                        # If multiple flag columns for a criterion, take the maximum value across flags.
                        # Keep as float so fractional flag values (e.g., 0.5) are preserved instead of being cast to int.
                        crit_flag = filtered_df[cols].max(axis=1).fillna(0).astype(float)
                    else:
                        # No flag columns created for this criterion; assume 0 contribution
                        crit_flag = pd.Series(0, index=filtered_df.index)

                    # Contribution is weight * flag (will be 0 or weight)
                    weighted_sum = weighted_sum + (crit_flag.astype(float) * float(weight))

                # Final weighted average divided by 100
                # store as `weighted_average` (snake_case) per request
                # Keep precision and round to 4 decimal places for display and ranking
                filtered_df['weighted_average'] = (weighted_sum / 100.0).round(4).astype(float)
                print(f"Computed 'weighted_average' column for {len(filtered_df)} rows")
            except Exception as e:
                print('Error computing weighted average column:', e)
            # Add ranking column based on 'weighted_average'. Ties receive the same rank (dense ranking),
            # higher weighted average receives better rank (1 = highest).
            try:
                filtered_df['weighted_average_rank'] = (
                    filtered_df['weighted_average']
                    .rank(method='dense', ascending=False)
                    .fillna(0)
                    .astype(int)
                )
                print("Computed 'weighted_average_rank' column")
            except Exception as e:
                print('Error computing rank column:', e)
            
            # Save filtered data to Excel in `saved_output` directory at repository root
            output_filename = f"analog_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
            output_dir = os.path.join(base_dir, '..', 'saved_output')
            try:
                os.makedirs(output_dir, exist_ok=True)
            except Exception as e:
                print(f"Could not create output directory {output_dir}: {e}")
            output_path = os.path.join(output_dir, output_filename)
            
            # Export: write the full filtered DataFrame (all columns) so user receives complete data
            # default diagnostics
            export_used_fallback = False
            flag_col_names = [f['column'] for f in flag_columns_added]
            include_cols = list(filtered_df.columns)
            final_cols = list(filtered_df.columns)

            try:
                output_df = filtered_df.copy()
                # If ranking column exists, sort by it ascending so rank 1 is first
                if 'weighted_average_rank' in output_df.columns:
                    try:
                        output_df = output_df.sort_values(by='weighted_average_rank', ascending=True)
                    except Exception as _:
                        pass

                # Before writing, append a suffix for Fixed criteria columns so user can
                # easily identify which columns were fixed selections.
                try:
                    rename_map = {}
                    for crit_name, wt in weightages.items():
                        if wt == 'Fixed':
                            # Map snake_case criterion -> excel column name from column_mapping
                            excel_col = column_mapping.get(crit_name)
                            if not excel_col:
                                excel_col = crit_name
                            # If the excel_col exists in output_df, rename it to include suffix
                            if excel_col in output_df.columns:
                                new_name = f"{excel_col}_fixed"
                                # Avoid clobbering an existing column name
                                if new_name in output_df.columns:
                                    # if already present, skip
                                    continue
                                rename_map[excel_col] = new_name
                    if rename_map:
                        output_df = output_df.rename(columns=rename_map)
                        # Update diagnostics as well
                        final_cols = list(output_df.columns)
                except Exception as e:
                    print(f"Error while adding _fixed suffix to columns: {e}")

                # Log what we're writing
                print(f"Writing full filtered DataFrame with {len(output_df)} rows and {len(final_cols)} columns to: {output_path}")
                # Write the full filtered DataFrame to Excel
                output_df.to_excel(output_path, index=False, sheet_name='Filtered Results')
            except Exception as e:
                # Fallback: write full filtered_df if anything goes wrong
                print('Error exporting filtered dataframe, writing full filtered dataframe as fallback:', e)
                filtered_df.to_excel(output_path, index=False, sheet_name='Filtered Results')
                export_used_fallback = True

            # Return full weightages (including 'Fixed') so frontend can display fixed entries
            numerical_total = sum(v for v in weightages.values() if isinstance(v, (int, float)))

            response = {
                "request_id": str(uuid.uuid4()),
                "selected_criteria_count": len(selected_criteria),
                "selected_criteria": list(selected_criteria.keys()),
                "criteria_values": criteria_values,
                "weightages": weightages,
                "total_count": total_count,
                "filtered_count": filtered_count,
                "applied_filters": applied_filters,
                "message": f"✓ Showing criteria with filtered values based on {filtered_count} matching records (from {total_count} total)",
                "output_file": output_filename,
                "output_path": output_path,
                "total_weightage": numerical_total
            }

            # Add diagnostics so frontend can verify what was exported
            response['export_diagnostics'] = {
                'export_used_fallback': export_used_fallback,
                'filtered_count': filtered_count,
                'final_cols_count': len(final_cols) if final_cols is not None else 0,
                'final_cols': final_cols,
                'flag_columns': flag_col_names,
                'included_original_columns': include_cols
            }

            # Include selected criteria column data (rows) in the JSON response so frontend can render a table.
            try:
                # Map selected criteria (snake_case) to the best-matching DataFrame column names
                # This avoids accidentally returning flag columns (which are 0/1) when the
                # original Excel column name has whitespace or slight differences.
                def find_best_column(df_cols, target_name):
                    if not target_name:
                        return None
                    for col in df_cols:
                        try:
                            if col == target_name:
                                return col
                        except Exception:
                            continue
                    t = str(target_name).strip().casefold()
                    for col in df_cols:
                        try:
                            if isinstance(col, str) and col.strip().casefold() == t:
                                return col
                        except Exception:
                            continue
                    # try contains match
                    for col in df_cols:
                        try:
                            if isinstance(col, str) and t in col.strip().casefold():
                                return col
                        except Exception:
                            continue
                    return None

                selected_cols = []
                for crit in selected_criteria.keys():
                    excel_col = None
                    try:
                        excel_col = column_mapping.get(crit)
                    except Exception:
                        excel_col = None
                    if not excel_col:
                        excel_col = crit

                    best_col = find_best_column(output_df.columns, excel_col)
                    if best_col:
                        selected_cols.append(best_col)

                # If no selected columns found, fallback to a few sensible defaults
                if not selected_cols:
                    selected_cols = final_cols[:10] if final_cols else []

                # Prepare display rows: prefer original data columns; if not available,
                # derive displayed values from flag columns (show label when flag>0, else 0)
                # Build helper maps from flag columns to their original criterion and value
                flag_value_map = {}
                flag_map_by_crit = {}
                for f in flag_columns_added:
                    crit = f.get('criterion')
                    col = f.get('column')
                    val = f.get('value')
                    if col:
                        flag_value_map[col] = val
                        flag_map_by_crit.setdefault(crit, []).append(col)

                # Build display DataFrame
                display_df = pd.DataFrame(index=output_df.index)
                display_cols = []

                def find_best_column(df_cols, target_name):
                    if not target_name:
                        return None
                    for col in df_cols:
                        try:
                            if col == target_name:
                                return col
                        except Exception:
                            continue
                    t = str(target_name).strip().casefold()
                    for col in df_cols:
                        try:
                            if isinstance(col, str) and col.strip().casefold() == t:
                                return col
                        except Exception:
                            continue
                    for col in df_cols:
                        try:
                            if isinstance(col, str) and t in col.strip().casefold():
                                return col
                        except Exception:
                            continue
                    return None

                for crit in selected_criteria.keys():
                    excel_col = None
                    try:
                        excel_col = column_mapping.get(crit)
                    except Exception:
                        excel_col = None
                    if not excel_col:
                        excel_col = crit

                    # Determine display column header (friendly)
                    display_header = CRITERIA_DISPLAY_NAMES.get(crit, crit.replace('_', ' ').title())
                    display_cols.append(display_header)

                    # Try to find original data column in output_df
                    best_col = find_best_column(output_df.columns, excel_col)
                    crit_flag_cols = flag_map_by_crit.get(crit, [])

                    if best_col and best_col in output_df.columns and (not crit_flag_cols or best_col not in crit_flag_cols):
                        # Use the original data column values
                        display_df[display_header] = output_df[best_col].fillna('')
                    elif crit_flag_cols:
                        # Derive value from flag columns: choose the flag with highest value per row
                        flags_df = output_df[crit_flag_cols].fillna(0).astype(float)
                        if not flags_df.empty:
                            # index of max flag per row
                            max_vals = flags_df.max(axis=1)
                            # where max is 0, show 0; otherwise map to the corresponding label
                            derived = []
                            for idx, mv in max_vals.iteritems():
                                if mv == 0 or pd.isna(mv):
                                    derived.append(0)
                                else:
                                    # find first flag column with value == mv
                                    row = flags_df.loc[idx]
                                    matched_cols = [c for c, v in row.items() if v == mv]
                                    if matched_cols:
                                        # map flag column to its label/value
                                        label = flag_value_map.get(matched_cols[0], str(matched_cols[0]))
                                        derived.append(label)
                                    else:
                                        derived.append(0)
                            display_df[display_header] = pd.Series(derived, index=output_df.index)
                        else:
                            display_df[display_header] = pd.Series([''] * len(output_df), index=output_df.index)
                    else:
                        # No data or flags available — fill with blanks
                        display_df[display_header] = output_df.get(excel_col, pd.Series([''] * len(output_df), index=output_df.index))

                # Prepare rows data (limit to 2000 rows to avoid huge payloads)
                max_rows = 2000
                total_rows = len(output_df)
                rows_to_send = display_df[display_cols].fillna('').astype(str)
                # Replace explicit zero-string representations with '-' for display
                rows_to_send = rows_to_send.replace({
                    '0': '-', '0.0': '-', '0.00': '-', '0.0000': '-'
                })
                truncated = False
                if total_rows > max_rows:
                    rows_to_send = rows_to_send.head(max_rows)
                    truncated = True

                rows_list = rows_to_send.to_dict(orient='records')

                response['selected_columns'] = display_cols
                response['rows'] = rows_list
                response['rows_truncated'] = truncated
                response['rows_total'] = total_rows
            except Exception as e:
                print(f"Error preparing rows for response: {e}")

            return jsonify(response), 200
        
        else:
            # Old format: Validate request using Pydantic model
            launch_request = LaunchCriteriaRequest(**data)
            
            # Calculate readiness based on criteria
            passed = []
            failed = []
            
            # Check optional readiness criteria if provided
            if launch_request.market_readiness is not None:
                if launch_request.market_readiness:
                    passed.append("Market readiness")
                else:
                    failed.append("Market readiness")
            
            if launch_request.qa_status is not None:
                if launch_request.qa_status:
                    passed.append("QA status")
                else:
                    failed.append("QA status")
                    
            if launch_request.monitoring_in_place is not None:
                if launch_request.monitoring_in_place:
                    passed.append("Monitoring in place")
                else:
                    failed.append("Monitoring in place")
                    
            if launch_request.stakeholder_approval is not None:
                if launch_request.stakeholder_approval:
                    passed.append("Stakeholder approval")
                else:
                    failed.append("Stakeholder approval")
            
            # Calculate readiness score
            total_criteria = len(passed) + len(failed)
            readiness_score = (len(passed) / total_criteria * 100) if total_criteria > 0 else 0
            ready_to_launch = len(failed) == 0 and total_criteria > 0
            
            response = LaunchResponse(
                request_id=str(uuid.uuid4()),
                project_name=f"{launch_request.brand} - {launch_request.indication}",
                launch_type=launch_request.launch_type or LaunchType.FULL_LAUNCH,
                ready_to_launch=ready_to_launch,
                readiness_score=readiness_score,
                passed_criteria=passed,
                failed_criteria=failed,
                warnings=[] if ready_to_launch else ["Some criteria not met"],
                recommendations=[
                    "Complete all failed criteria before proceeding"
                ] if not ready_to_launch else ["Ready to proceed with launch"],
                estimated_launch_date=launch_request.target_launch_date or launch_request.launch_date
            )
            
            return jsonify(response.model_dump()), 200
        
    except ValidationError as e:
        return jsonify({"error": "Validation failed", "details": e.errors()}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/criteria-values/<criterion>', methods=['GET'])
def get_criterion_values(criterion):
    """
    Get unique values for a specific criterion from the launch data
    
    Args:
        criterion: Name of the criterion/column
        
    Returns:
        JSON with unique values for the criterion
    """
    try:
        # Column name mapping from frontend to Excel columns
        column_mapping = {
            'therapy_area': 'Therapy area',
            'indication': 'Indication',
            'brand': 'Brand',
            'company': 'Company ',
            'regimen': 'Regimen',
            'size_of_market_25_clarivate': "Size of market in '25 (in terms of no of pats)\nSource : Clarivate report",
            'size_of_market_25_forecast': "Size of mkt in '25 from forecast model",
            'pct_pats_approved_biomarker': '% of pats approved for biomarker',
            'molecule': 'Molecule',
            'molecule_type': 'Small molecule/biologics',
            'pct_25_mkt_generics': "% of '25 mkt being treated  w generics",
            'direct_competitors': 'Direct competitors (within MOA during launch)',
            'indirect_competitors': 'Indirect competitors',
            'mechanism_of_action': 'Mechanism of action',
            'route_of_administration': 'Route of Administration',
            'launch_date': 'Launch date',
            'line': 'Line',
            'biomarker_sub_segment': 'Biomarker/Sub segment',
            'trial': 'Trial',
            'warnings_bb': 'Warnings (BB)',
            'rems_or_similar': 'REMS or similar regulatory control',
            'new_patient_share_data_available': 'New patient share data available since launch (Y/N)',
            'data_source': 'Source : APLD/Chart Audit/MR/FC',
            'commercial_payer_mix': 'Commercial_payer_mix',
            'medicare_payer_mix': 'Medicare_payer_mix',
            'medicaid_payer_mix': 'Medicaid_payer_mix',
            'others_payer_mix': 'Others_payer_mix',
            'access_restrictions_jun23': "Access restrictions-Jun'23",
            'access_restrictions_dec23': "Access restrictions-Dec'23",
            'access_restrictions_jun24': "Access restrictions-Jun'24",
            'access_restrictions_dec24': "Access restrictions-Dec'24",
            'access_restrictions_jun25': "Access restrictions-Jun'25",
            'dosing_frequency': 'Dosing frequency',
            'duration': 'Duration (no of cycles/until progression)',
            'dosing_strength': 'Dosing strength',
            'dosing': 'Dosing',
            'efficacy_safety': 'Efficacy/safety',
            'efficacy_ranking': 'Efficacy Ranking',
            'safety_ranking': 'Safety Ranking',
            'usa_net_sales_fy24': "USA Net sales by Brand  (recent FY'24)",
            "ww_net_sales_fy24": "WW Net sales by Brand  (recent FY'24)",
        }
        
        # Get the Excel column name
        excel_column = column_mapping.get(criterion)
        
        if not excel_column:
            return jsonify({"error": f"Unknown criterion: {criterion}"}), 400
        
        # Load launch data
        df = data_loader.load_launch_data(sheet_name="Summary")
        
        # Check if column exists
        if excel_column not in df.columns:
            return jsonify({"error": f"Column '{excel_column}' not found in data"}), 404
        
        # Get unique values, excluding NaN/None
        unique_values = df[excel_column].dropna().unique().tolist()
        
        # Sort values (convert to string first for mixed types and trim whitespace)
        try:
            unique_values = sorted([str(v).strip() for v in unique_values if str(v).strip() != ''])
        except:
            unique_values = [str(v).strip() for v in unique_values if str(v).strip() != '']
        
        # Create response using Pydantic model
        response = CriteriaValuesResponse(
            criterion=criterion,
            column_name=excel_column,
            values=unique_values,
            count=len(unique_values)
        )
        
        return jsonify(response.model_dump()), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/criteria', methods=['GET'])
def get_criteria():
    """API endpoint to get available criteria dynamically from Excel with whitelist validation"""
    try:
        # Get the base directory (project root)
        base_dir = os.path.dirname(os.path.abspath(__file__))
        excel_path = os.path.join(base_dir, 'data', 'launch', 'Analog Launch Library repository.xlsx')
        df = pd.read_excel(excel_path, sheet_name='Summary', header=2, usecols='B:ZZ')
        
        # Get all column names from Excel
        excel_columns = df.columns.tolist()
        
        # Filter to only include whitelisted columns
        criteria = []
        for col in excel_columns:
            # Convert column name to snake_case for matching
            col_snake = col.lower().replace(' ', '_').replace('(', '').replace(')', '').replace('/', '_').replace("'", '')
            col_snake = col_snake.replace('__', '_').strip('_')
            
            # Only include if it's in the whitelist
            if col_snake in ALLOWED_CRITERIA:
                criteria.append({
                    'name': col_snake,
                    'display_name': col,
                    'excel_column': col
                })
        
        # Ensure we maintain the order of the whitelist
        criteria_dict = {c['name']: c for c in criteria}
        ordered_criteria = [criteria_dict[name] for name in ALLOWED_CRITERIA if name in criteria_dict]
        
        return jsonify({
            'success': True,
            'criteria': ordered_criteria,
            'total_count': len(ordered_criteria),
            'allowed_count': len(ALLOWED_CRITERIA),
            'whitelist': ALLOWED_CRITERIA
        }), 200
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e),
            'criteria': []
        }), 500


@app.route('/api/filter-by-fixed-criteria', methods=['POST'])
def filter_by_fixed_criteria():
    """Filter data based on fixed criteria selections and return filtered dropdown values for all criteria"""
    try:
        data = request.get_json()
        fixed_criteria = data.get('fixed_criteria', {})
        
        print(f"Received fixed_criteria: {fixed_criteria}")  # Debug log
        
        if not fixed_criteria:
            return jsonify({"error": "No fixed criteria provided"}), 400
        
        # Load launch data
        base_dir = os.path.dirname(os.path.abspath(__file__))
        excel_path = os.path.join(base_dir, 'data', 'launch', 'Analog Launch Library repository.xlsx')
        
        print(f"Loading Excel from: {excel_path}")  # Debug log
        
        if not os.path.exists(excel_path):
            return jsonify({"error": f"Excel file not found at {excel_path}"}), 404
        
        df = pd.read_excel(excel_path, sheet_name='Summary', header=2, usecols='B:ZZ')
        
        # Trim whitespace from all string columns
        for col in df.columns:
            if df[col].dtype == 'object':
                df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)
        
        total_count = len(df)
        print(f"Total rows loaded: {total_count}")  # Debug log
        
        # Create column mapping from snake_case to Excel columns for fixed criteria
        fixed_column_mapping = {
            'therapy_area': 'Therapy area',
            'indication': 'Indication',
            'route_of_administration': 'Route of Administration'
        }
        
        # Apply filters based on fixed criteria
        filtered_df = df.copy()
        for criterion_name, selected_values in fixed_criteria.items():
            excel_column = fixed_column_mapping.get(criterion_name)
            print(f"Filtering {criterion_name} -> {excel_column} with values: {selected_values}")  # Debug log
            
            if excel_column and excel_column in filtered_df.columns and selected_values:
                # Filter rows where column value is in selected values
                filtered_df = filtered_df[filtered_df[excel_column].isin(selected_values)]
                print(f"Rows after filtering {criterion_name}: {len(filtered_df)}")  # Debug log
        
        filtered_count = len(filtered_df)
        print(f"Final filtered count: {filtered_count}")  # Debug log
        
        # Now get unique values for all other criteria from the filtered data
        # Complete column mapping for all criteria
        all_column_mapping = {
            'therapy_area': 'Therapy area',
            'indication': 'Indication',
            'brand': 'Brand',
            'company': 'Company',
            'regimen': 'Regimen',
            'size_of_market_25_clarivate': "Size of market ('25 clarivate)",
            'size_of_market_25_forecast': "Size of market ('25 forecast)",
            'pct_pats_approved_biomarker': '% pats approved for biomarker',
            'molecule': 'Molecule',
            'molecule_type': 'Small molecule/biologics',
            'pct_25_mkt_generics': "% of '25 mkt being treated  w generics",
            'direct_competitors': 'Direct competitors (within MOA during launch)',
            'indirect_competitors': 'Indirect competitors',
            'mechanism_of_action': 'Mechanism of action',
            'route_of_administration': 'Route of Administration',
            'launch_date': 'Launch date',
            'line': 'Line',
            'biomarker_sub_segment': 'Biomarker/Sub segment',
            'trial': 'Trial',
            'warnings_bb': 'Warnings (BB)',
            'rems_or_similar': 'REMS or similar regulatory control',
            'new_patient_share_data_available': 'New patient share data available since launch (Y/N)',
            'data_source': 'Source : APLD/Chart Audit/MR/FC',
            'commercial_payer_mix': 'Commercial_payer_mix',
            'medicare_payer_mix': 'Medicare_payer_mix',
            'medicaid_payer_mix': 'Medicaid_payer_mix',
            'others_payer_mix': 'Others_payer_mix',
            'access_restrictions_jun23': "Access restrictions-Jun'23",
            'access_restrictions_dec23': "Access restrictions-Dec'23",
            'access_restrictions_jun24': "Access restrictions-Jun'24",
            'access_restrictions_dec24': "Access restrictions-Dec'24",
            'access_restrictions_jun25': "Access restrictions-Jun'25",
            'dosing_frequency': 'Dosing frequency',
            'duration': 'Duration (no of cycles/until progression)',
            'dosing_strength': 'Dosing strength',
            'dosing': 'Dosing',
            'efficacy_safety': 'Efficacy/safety',
            'efficacy_ranking': 'Efficacy Ranking',
            'safety_ranking': 'Safety Ranking',
            'usa_net_sales_fy24': "USA Net sales by Brand  (recent FY'24)",
            "ww_net_sales_fy24": "WW Net sales by Brand  (recent FY'24)",
        }
        
        # Get filtered values for each criterion
        criteria_values = {}
        for criterion_name, excel_column in all_column_mapping.items():
            if excel_column in filtered_df.columns:
                unique_values = filtered_df[excel_column].dropna().unique().tolist()
                # Sort values and trim whitespace
                try:
                    unique_values = sorted([str(v).strip() for v in unique_values if str(v).strip() != ''])
                except:
                    unique_values = [str(v).strip() for v in unique_values if str(v).strip() != '']
                
                criteria_values[criterion_name] = unique_values
        
        return jsonify({
            "success": True,
            "total_count": total_count,
            "filtered_count": filtered_count,
            "criteria_values": criteria_values,
            "message": f"Data filtered successfully. {filtered_count} records match your criteria."
        }), 200
        
    except Exception as e:
        print(f"Error in filter_by_fixed_criteria: {str(e)}")  # Debug log
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
