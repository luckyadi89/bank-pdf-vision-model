import os
import time
import uuid
import logging
import subprocess
import tempfile
import shutil
from typing import List, Optional
from logging.handlers import RotatingFileHandler

from flask import Flask, request, send_file, jsonify, g
from flask_cors import CORS
from werkzeug.utils import secure_filename

import pandas as pd
import tabula
import pdfplumber

try:
    import camelot  # type: ignore
except Exception:
    camelot = None  # Optional; we log if not present


UPLOAD_FOLDER = 'uploads'
DOWNLOAD_FOLDER = 'downloads'
LOGS_FOLDER = 'logs'
ALLOWED_EXTENSIONS = {'pdf'}

# Feature flags via env
ENABLE_OCR = os.getenv('ENABLE_OCR', 'true').lower() == 'true'
OCR_ENGINE = os.getenv('OCR_ENGINE', 'ocrmypdf')  # 'ocrmypdf' or 'none'
JAVA_TOOL_OPTIONS = os.environ.get('JAVA_TOOL_OPTIONS', '-Xms256m -Xmx2g')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
os.makedirs(LOGS_FOLDER, exist_ok=True)

app = Flask(__name__)
CORS(app)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['DOWNLOAD_FOLDER'] = DOWNLOAD_FOLDER


# --------------------------
# Logging configuration
# --------------------------
class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.request_id = getattr(g, 'request_id', '-')
        except Exception:
            record.request_id = '-'
        return True


logger = logging.getLogger('bank_pdf_to_excel')
logger.setLevel(logging.INFO)

log_format = logging.Formatter('%(asctime)s | %(levelname)s | %(request_id)s | %(message)s')

file_handler = RotatingFileHandler(
    os.path.join(LOGS_FOLDER, 'log.txt'), maxBytes=5_000_000, backupCount=3, encoding='utf-8'
)
file_handler.setFormatter(log_format)
file_handler.addFilter(RequestIdFilter())

console_handler = logging.StreamHandler()
console_handler.setFormatter(log_format)
console_handler.addFilter(RequestIdFilter())

if not logger.handlers:
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

app.logger.handlers = logger.handlers
app.logger.setLevel(logger.level)


# --------------------------
# Utility checks
# --------------------------
def _cmd_exists(cmd: List[str]) -> bool:
    try:
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        return True
    except Exception:
        return False


def _has_java() -> bool:
    return _cmd_exists(['java', '-version'])


def _has_ghostscript() -> bool:
    # Windows uses gswin64c.exe; Linux/Mac use gs
    return _cmd_exists(['gs', '--version']) or _cmd_exists(['gswin64c', '-version'])


def _has_ocrmypdf() -> bool:
    return _cmd_exists(['ocrmypdf', '--version'])


java_home = os.environ.get('JAVA_HOME')
if java_home:
    logger.info(f'JAVA_HOME detected: {java_home}')
else:
    logger.warning('JAVA_HOME not set. tabula-py requires Java. Ensure Java is installed and on PATH.')
logger.info(f'Java available: {_has_java()} | Ghostscript available: {_has_ghostscript()} | ocrmypdf available: {_has_ocrmypdf()}')


# --------------------------
# Request lifecycle logging
# --------------------------
@app.before_request
def _before_request_logging():
    g.request_id = str(uuid.uuid4())
    g._start_time = time.perf_counter()
    logger.info(f"REQ START {request.method} {request.path} from {request.remote_addr}")


@app.after_request
def _after_request_logging(response):
    try:
        duration_ms = (time.perf_counter() - getattr(g, '_start_time', time.perf_counter())) * 1000.0
        logger.info(f"REQ END   {request.method} {request.path} -> {response.status_code} in {duration_ms:.1f} ms")
    except Exception:
        pass
    return response


@app.errorhandler(404)
def _not_found(e):
    logger.warning(f"404 Not Found: {request.method} {request.path}")
    return jsonify({'error': 'Not Found', 'path': request.path}), 404


@app.errorhandler(Exception)
def _unhandled_exception(e):
    logger.exception(f"Unhandled error at {request.method} {request.path}: {e}")
    return jsonify({'success': False, 'message': 'Internal Server Error', 'requestId': getattr(g, 'request_id', '-') }), 500


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# --------------------------
# Extraction helpers
# --------------------------
def has_extractable_text(pdf_path: str, max_pages: int = 3) -> bool:
    logger.info(f'Checking extractable text in {pdf_path}')
    try:
        with pdfplumber.open(pdf_path) as pdf:
            pages_to_check = min(len(pdf.pages), max_pages)
            total_chars = 0
            for i in range(pages_to_check):
                txt = pdf.pages[i].extract_text() or ''
                total_chars += len(txt.strip())
            logger.info(f'Extractable text characters (first {pages_to_check} pages): {total_chars}')
            return total_chars > 10
    except Exception as e:
        logger.warning(f'pdfplumber text check failed: {e}')
        return False


def extract_with_tabula(pdf_path: str) -> List[pd.DataFrame]:
    if not _has_java():
        logger.warning('Java not available; skipping tabula.')
        return []
    os.environ['JAVA_TOOL_OPTIONS'] = JAVA_TOOL_OPTIONS
    logger.info('Trying Tabula (lattice=True)')
    try:
        dfs = tabula.read_pdf(pdf_path, pages='all', multiple_tables=True, lattice=True)
        dfs = [df for df in (dfs or []) if isinstance(df, pd.DataFrame) and not df.empty]
        logger.info(f'Tabula(lattice) tables: {len(dfs)}')
        if dfs:
            return dfs
    except Exception as e:
        logger.warning(f'Tabula(lattice) failed: {e}')

    logger.info('Trying Tabula (stream=True)')
    try:
        dfs = tabula.read_pdf(pdf_path, pages='all', multiple_tables=True, stream=True, guess=True)
        dfs = [df for df in (dfs or []) if isinstance(df, pd.DataFrame) and not df.empty]
        logger.info(f'Tabula(stream) tables: {len(dfs)}')
        return dfs
    except Exception as e:
        logger.warning(f'Tabula(stream) failed: {e}')
        return []


def extract_with_camelot(pdf_path: str) -> List[pd.DataFrame]:
    if camelot is None:
        logger.warning('Camelot not installed; skipping.')
        return []
    if not _has_ghostscript():
        logger.warning('Ghostscript not available; Camelot may fail.')
    out: List[pd.DataFrame] = []
    logger.info('Trying Camelot (flavor="lattice")')
    try:
        tables = camelot.read_pdf(pdf_path, pages='all', flavor='lattice')
        out.extend([t.df for t in tables if not t.df.empty])
        logger.info(f'Camelot(lattice) tables: {len(out)}')
        if out:
            return out
    except Exception as e:
        logger.warning(f'Camelot(lattice) failed: {e}')

    logger.info('Trying Camelot (flavor="stream")')
    try:
        tables = camelot.read_pdf(pdf_path, pages='all', flavor='stream')
        out.extend([t.df for t in tables if not t.df.empty])
        logger.info(f'Camelot(stream) tables: {len(out)}')
    except Exception as e:
        logger.warning(f'Camelot(stream) failed: {e}')
    return out


def ocr_to_searchable(pdf_path: str) -> Optional[str]:
    if not ENABLE_OCR or OCR_ENGINE.lower() != 'ocrmypdf':
        logger.info('OCR disabled or engine not selected; skipping OCR.')
        return None
    if not _has_ocrmypdf():
        logger.warning('ocrmypdf is not installed; skipping OCR.')
        return None
    tmp_dir = tempfile.mkdtemp(prefix='ocr_')
    out_pdf = os.path.join(tmp_dir, 'searchable.pdf')
    cmd = [
        'ocrmypdf',
        '--skip-text',        # OCR only pages without text
        '--force-ocr',        # still ensure a text layer is produced
        '--output-type', 'pdfa',
        '--optimize', '0',
        pdf_path,
        out_pdf
    ]
    logger.info(f'Running OCR: {" ".join(cmd)}')
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, text=True)
        logger.info(f'ocrmypdf exit={res.returncode}')
        if res.returncode != 0:
            logger.warning(f'ocrmypdf stderr: {res.stderr[:500]}')
            shutil.rmtree(tmp_dir, ignore_errors=True)
            return None
        return out_pdf
    except Exception as e:
        logger.warning(f'ocrmypdf failed: {e}')
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None


def extract_tables_robust(original_pdf: str) -> List[pd.DataFrame]:
    # Step 1: If text present, try Tabula then Camelot
    if has_extractable_text(original_pdf):
        dfs = extract_with_tabula(original_pdf)
        if dfs:
            return dfs
        dfs = extract_with_camelot(original_pdf)
        if dfs:
            return dfs

    # Step 2: OCR to searchable, then retry
    searchable_pdf = ocr_to_searchable(original_pdf)
    try:
        if searchable_pdf and os.path.exists(searchable_pdf):
            dfs = extract_with_tabula(searchable_pdf)
            if dfs:
                return dfs
            dfs = extract_with_camelot(searchable_pdf)
            if dfs:
                return dfs
    finally:
        # cleanup OCR temp dir
        if searchable_pdf:
            try:
                tmp_root = os.path.dirname(searchable_pdf)
                shutil.rmtree(tmp_root, ignore_errors=True)
                logger.info(f'Removed OCR temp directory: {tmp_root}')
            except Exception:
                pass

    return []


def write_excel(tables: List[pd.DataFrame], out_path: str):
    logger.info(f'Filtering and merging tables for Excel: {out_path}')
    # Heuristic: keep tables with at least 4 columns and at least 2 of the expected headers
    expected_headers = [
        'Transaction Date', 'Value Date', 'Description', 'Withdrawals', 'Deposits', 'Running Balance',
        'Cheque No/ Reference No', 'Chq/Ref No', 'Balance', 'Particulars', 'Amount', 'Date'
    ]
    filtered = []
    for i, df in enumerate(tables):
        if df.empty:
            continue
        # Remove unnamed columns safely
        try:
            unnamed_mask = df.columns.astype(str).str.contains('^Unnamed', case=False, regex=True)
            df_clean = df.loc[:, ~unnamed_mask]
        except Exception:
            df_clean = df
        
        cols = [str(c).strip() for c in df_clean.columns]
        # Heuristic: at least 4 columns, at least 2 expected headers
        match_count = sum(any(h.lower() in c.lower() for c in cols) for h in expected_headers)
        if len(cols) >= 4 and match_count >= 2 and df_clean.shape[0] > 0:
            logger.info(f'Keeping table {i} with columns: {cols}')
            filtered.append(df_clean)
        else:
            logger.info(f'Discarding table {i} with columns: {cols}')
    if filtered:
        merged = pd.concat(filtered, ignore_index=True)
        with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
            merged.to_excel(writer, index=False, sheet_name='Transactions')
        logger.info(f'Wrote merged table shape={merged.shape} to {out_path}')
    else:
        with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
            pd.DataFrame().to_excel(writer, index=False, sheet_name='Sheet1')
        logger.info('No suitable tables found, wrote empty Excel.')


# --------------------------
# Routes
# --------------------------
@app.route('/api/convert', methods=['POST'])
def convert_pdf_to_excel():
    logger.info('Entered convert_pdf_to_excel handler')
    if 'pdf' not in request.files:
        logger.warning('No file part in request')
        return jsonify({'success': False, 'message': 'No file part', 'requestId': g.request_id}), 400

    file = request.files['pdf']
    if file.filename == '':
        logger.warning('Empty filename uploaded')
        return jsonify({'success': False, 'message': 'No selected file', 'requestId': g.request_id}), 400
    if not allowed_file(file.filename):
        logger.warning('Invalid file type uploaded')
        return jsonify({'success': False, 'message': 'Invalid file type', 'requestId': g.request_id}), 400

    filename = secure_filename(file.filename)
    pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], f'{uuid.uuid4()}_{filename}')
    file.save(pdf_path)
    try:
        size = os.path.getsize(pdf_path)
    except Exception:
        size = -1
    logger.info(f'Saved upload to {pdf_path} (size={size} bytes)')

    try:
        tables = extract_tables_robust(pdf_path)
        table_count = len(tables)
        logger.info(f'Extraction yielded {table_count} table(s)')

        if table_count == 0:
            msg = 'No tables found. Ensure Java (for Tabula) or Ghostscript (for Camelot) is installed. For scanned PDFs, enable OCR.'
            return jsonify({'success': False, 'message': msg, 'requestId': g.request_id}), 422

        base = os.path.splitext(os.path.basename(filename))[0]
        excel_filename = f'bank-statement-{base}-{uuid.uuid4().hex[:8]}.xlsx'
        excel_path = os.path.join(app.config['DOWNLOAD_FOLDER'], excel_filename)
        write_excel(tables, excel_path)

        try:
            out_size = os.path.getsize(excel_path)
            logger.info(f'Excel written: {excel_path} (size={out_size} bytes)')
        except Exception:
            logger.info('Excel file size unavailable')

        return jsonify({
            'success': True,
            'message': f'Converted {table_count} table(s) to Excel',
            'downloadUrl': f'/api/download/{excel_filename}',
            'requestId': g.request_id
        })
    except Exception as e:
        logger.exception(f'Error during conversion: {e}')
        return jsonify({'success': False, 'message': f'Error: {str(e)}', 'requestId': g.request_id}), 500
    finally:
        try:
            os.remove(pdf_path)
            logger.info(f'Removed uploaded PDF {pdf_path}')
        except Exception as cleanup_err:
            logger.warning(f'Failed to remove uploaded PDF {pdf_path}: {cleanup_err}')


@app.route('/api/download/<filename>', methods=['GET'])
def download_file(filename):
    file_path = os.path.join(app.config['DOWNLOAD_FOLDER'], filename)
    if os.path.exists(file_path):
        try:
            size = os.path.getsize(file_path)
        except Exception:
            size = -1
        logger.info(f'Download request for {file_path} (size={size} bytes)')
        return send_file(file_path, as_attachment=True)
    else:
        logger.warning(f'Download file not found: {file_path}')
        return jsonify({'error': 'File not found', 'requestId': g.request_id}), 404


@app.route('/api/health', methods=['GET'])
def health():
    logger.info('Health check requested')
    return jsonify({
        'status': 'OK',
        'message': 'Python server is running',
        'java': _has_java(),
        'ghostscript': _has_ghostscript(),
        'ocrmypdf': _has_ocrmypdf(),
        'requestId': g.request_id
    })


if __name__ == '__main__':
    logger.info('Starting Flask server on 0.0.0.0:5000')
    # Disable Flask's default noisy logger duplication
    werk_log = logging.getLogger('werkzeug')
    werk_log.setLevel(logging.WARNING)
    app.run(host='0.0.0.0', port=5000, debug=False)
    app.run(host='0.0.0.0', port=5000, debug=True)
import os
import time
import uuid
import logging
from logging.handlers import RotatingFileHandler
from flask import Flask, request, send_file, jsonify, g
from flask_cors import CORS
import pandas as pd
import tabula
from werkzeug.utils import secure_filename

UPLOAD_FOLDER = 'uploads'
DOWNLOAD_FOLDER = 'downloads'
LOGS_FOLDER = 'logs'
ALLOWED_EXTENSIONS = {'pdf'}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
os.makedirs(LOGS_FOLDER, exist_ok=True)

app = Flask(__name__)
CORS(app)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['DOWNLOAD_FOLDER'] = DOWNLOAD_FOLDER


# --------------------------
# Logging configuration
# --------------------------
class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Attach a request_id if available in Flask context
        try:
            record.request_id = getattr(g, 'request_id', '-')
        except Exception:
            record.request_id = '-'
        return True

logger = logging.getLogger('bank_pdf_to_excel')
logger.setLevel(logging.INFO)

log_format = logging.Formatter(
    '%(asctime)s | %(levelname)s | %(request_id)s | %(message)s'
)

file_handler = RotatingFileHandler(
    os.path.join(LOGS_FOLDER, 'log.txt'), maxBytes=5_000_000, backupCount=3, encoding='utf-8'
)
file_handler.setFormatter(log_format)
file_handler.addFilter(RequestIdFilter())

console_handler = logging.StreamHandler()
console_handler.setFormatter(log_format)
console_handler.addFilter(RequestIdFilter())

# Avoid duplicate handlers if reloaded
if not logger.handlers:
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

# Tie Flask app logger to our logger
app.logger.handlers = logger.handlers
app.logger.setLevel(logger.level)

java_home = os.environ.get('JAVA_HOME')
if java_home:
    logger.info(f'JAVA_HOME detected: {java_home}')
else:
    logger.warning('JAVA_HOME not set. tabula-py requires Java. Ensure Java is installed and on PATH.')


# --------------------------
# Request lifecycle logging
# --------------------------
@app.before_request
def _before_request_logging():
    g.request_id = str(uuid.uuid4())
    g._start_time = time.perf_counter()
    logger.info(
        f"REQ START {request.method} {request.path} from {request.remote_addr}"
    )


@app.after_request
def _after_request_logging(response):
    try:
        duration_ms = (time.perf_counter() - getattr(g, '_start_time', time.perf_counter())) * 1000.0
        logger.info(
            f"REQ END   {request.method} {request.path} -> {response.status_code} in {duration_ms:.1f} ms"
        )
    except Exception:
        # Do not break the response on logging failure
        pass
    return response


@app.errorhandler(404)
def _not_found(e):
    logger.warning(f"404 Not Found: {request.method} {request.path}")
    return jsonify({'error': 'Not Found', 'path': request.path}), 404


@app.errorhandler(Exception)
def _unhandled_exception(e):
    logger.exception(f"Unhandled error at {request.method} {request.path}: {e}")
    return jsonify({'success': False, 'message': 'Internal Server Error', 'requestId': getattr(g, 'request_id', '-') }), 500


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/api/convert', methods=['POST'])
def convert_pdf_to_excel():
    logger.info('Entered convert_pdf_to_excel handler')
    if 'pdf' not in request.files:
        logger.warning('No file part in request')
        return jsonify({'success': False, 'message': 'No file part', 'requestId': g.request_id}), 400
    file = request.files['pdf']
    if file.filename == '':
        logger.warning('Empty filename uploaded')
        return jsonify({'success': False, 'message': 'No selected file', 'requestId': g.request_id}), 400
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(pdf_path)
        try:
            file_size = os.path.getsize(pdf_path)
        except Exception:
            file_size = -1
        logger.info(f'Saved upload to {pdf_path} (size={file_size} bytes)')
        try:
            # Extract tables from PDF
            logger.info('Starting tabula.read_pdf with pages=all, multiple_tables=True, lattice=True')
            dfs = tabula.read_pdf(pdf_path, pages='all', multiple_tables=True, lattice=True)
            if dfs is None:
                logger.warning('tabula.read_pdf returned None')
                dfs = []
            logger.info(f'tabula.read_pdf returned {len(dfs)} tables')
            for i, _df in enumerate(dfs):
                try:
                    logger.info(f'  Table[{i}] shape={_df.shape} columns={list(_df.columns)}')
                except Exception:
                    logger.info(f'  Table[{i}] (unable to read shape/columns)')
            if not dfs or all(df.empty for df in dfs):
                logger.warning('No tables found in PDF')
                return jsonify({'success': False, 'message': 'No tables found in PDF', 'requestId': g.request_id}), 400
            # Concatenate all tables, drop all-unnamed columns, and write to a single sheet
            df = pd.concat(dfs, ignore_index=True)
            # Remove columns that are all 'Unnamed' or empty
            df = df.loc[:, ~df.columns.astype(str).str.contains('^Unnamed', case=False, regex=True)]
            try:
                logger.info(f'Concatenated DataFrame shape={df.shape}')
            except Exception:
                logger.info('Concatenated DataFrame shape unavailable')
            excel_filename = f"bank-statement-{os.path.splitext(filename)[0]}.xlsx"
            excel_path = os.path.join(app.config['DOWNLOAD_FOLDER'], excel_filename)
            logger.info(f'Writing Excel to {excel_path}')
            with pd.ExcelWriter(excel_path, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='Statement')
            try:
                out_size = os.path.getsize(excel_path)
                logger.info(f'Wrote Excel file (size={out_size} bytes)')
            except Exception:
                logger.info('Excel file size unavailable')
            # Clean up uploaded PDF
            try:
                os.remove(pdf_path)
                logger.info(f'Removed uploaded PDF {pdf_path}')
            except Exception as cleanup_err:
                logger.warning(f'Failed to remove uploaded PDF {pdf_path}: {cleanup_err}')
            return jsonify({
                'success': True,
                'message': f'Successfully converted to Excel',
                'downloadUrl': f'/api/download/{excel_filename}',
                'requestId': g.request_id
            })
        except Exception as e:
            if os.path.exists(pdf_path):
                try:
                    os.remove(pdf_path)
                    logger.info(f'Removed uploaded PDF after error {pdf_path}')
                except Exception as cleanup_err:
                    logger.warning(f'Failed to cleanup uploaded PDF after error {pdf_path}: {cleanup_err}')
            logger.exception(f'Error during conversion: {e}')
            return jsonify({'success': False, 'message': f'Error: {str(e)}', 'requestId': g.request_id}), 500
    else:
        logger.warning('Invalid file type uploaded')
        return jsonify({'success': False, 'message': 'Invalid file type', 'requestId': g.request_id}), 400

@app.route('/api/download/<filename>', methods=['GET'])
def download_file(filename):
    file_path = os.path.join(app.config['DOWNLOAD_FOLDER'], filename)
    if os.path.exists(file_path):
        try:
            size = os.path.getsize(file_path)
        except Exception:
            size = -1
        logger.info(f'Download request for {file_path} (size={size} bytes)')
        return send_file(file_path, as_attachment=True)
    else:
        logger.warning(f'Download file not found: {file_path}')
        return jsonify({'error': 'File not found', 'requestId': g.request_id}), 404

@app.route('/api/health', methods=['GET'])
def health():
    logger.info('Health check requested')
    return jsonify({'status': 'OK', 'message': 'Python server is running', 'requestId': g.request_id})

if __name__ == '__main__':
    logger.info('Starting Flask server on 0.0.0.0:5000')
    app.run(host='0.0.0.0', port=5000, debug=True)
