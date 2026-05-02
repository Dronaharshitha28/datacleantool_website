import os
import io
import re
import pandas as pd
import numpy as np
from flask import Flask, request, jsonify, render_template, send_file
from werkzeug.utils import secure_filename
import time

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max limit

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

ALLOWED_EXTENSIONS = {'csv', 'xls', 'xlsx'}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Global dictionary to store data temporarily (in a real app, use a database or session)
data_store = {}

@app.route('/')
def index():
    """Render the main UI."""
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    """Handle file upload and return preview."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
    
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)
        
        try:
            # Read data
            if filename.endswith('.csv'):
                df = pd.read_csv(file_path)
            else:
                df = pd.read_excel(file_path)
            
            # Store original dataframe
            file_id = filename
            data_store[file_id] = df
            
            # Pre-cleaning Analysis
            duplicate_rows = int(df.duplicated().sum())
            missing_values = int(df.isna().sum().sum())
            
            # Create a preview dataframe to send back
            preview_df = df.head(10).copy()
            
            # To animate the duplicates, we find which rows are duplicates in the preview
            # Note: For simple UI, we'll mark some rows randomly as "duplicate" or "null" 
            # if we want to visually show the animation, but let's actually mark real ones if possible.
            is_dup = preview_df.duplicated(keep=False)
            
            # Generate HTML table with specific classes for cells
            html_rows = []
            html_rows.append('<thead><tr>' + ''.join(f'<th>{col}</th>' for col in preview_df.columns) + '</tr></thead>')
            html_rows.append('<tbody>')
            
            for i, row in preview_df.iterrows():
                row_class = "duplicate-row" if is_dup[i] else ""
                html_cells = []
                for val in row:
                    if pd.isna(val):
                        html_cells.append('<td class="null-cell">NaN</td>')
                    else:
                        html_cells.append(f'<td>{val}</td>')
                html_rows.append(f'<tr class="{row_class}">' + ''.join(html_cells) + '</tr>')
            
            html_rows.append('</tbody>')
            preview_html = f'<table class="data-table">{"".join(html_rows)}</table>'

            # Get basic info
            info = {
                'rows': df.shape[0],
                'columns': df.shape[1],
                'duplicate_rows': duplicate_rows,
                'missing_values': missing_values,
            }
            
            return jsonify({
                'message': 'File uploaded successfully',
                'file_id': file_id,
                'preview': preview_html,
                'info': info
            })
            
        except Exception as e:
            return jsonify({'error': f'Error reading file: {str(e)}'}), 500
            
    return jsonify({'error': 'Invalid file type. Please upload CSV or Excel.'}), 400


@app.route('/clean', methods=['POST'])
def clean_data():
    """Perform data cleaning on the uploaded file."""
    try:
        data = request.json
        file_id = data.get('file_id')
        
        if not file_id or file_id not in data_store:
            return jsonify({'error': 'File not found. Please upload again.'}), 400
            
        df = data_store[file_id].copy()
        initial_rows = len(df)
        initial_missing = int(df.isna().sum().sum())
        
        report = {
            'duplicates_removed': 0,
            'missing_handled': 0,
            'columns_cleaned': []
        }
        
        # 1. Remove duplicate rows
        df.drop_duplicates(inplace=True)
        report['duplicates_removed'] = int(initial_rows - len(df))
        
        # Process each column
        for col in df.columns:
            col_type = df[col].dtype
            cleaned = False
            
            # 2. Handle Text columns (Standardize, remove extra spaces, special chars)
            if col_type == 'object':
                try:
                    df[col] = df[col].astype(str).apply(lambda x: re.sub(r'\s+', ' ', x.strip()) if pd.notna(x) and x != 'nan' else np.nan)
                    cleaned = True
                except:
                    pass
                        
            # 3. Handle Missing Values
            if df[col].isna().sum() > 0:
                if pd.api.types.is_numeric_dtype(col_type):
                    median_val = df[col].median()
                    df[col] = df[col].fillna(median_val)
                else:
                    if not df[col].mode().empty:
                        mode_val = df[col].mode()[0]
                        df[col] = df[col].fillna(mode_val)
                    else:
                        df[col] = df[col].fillna('Unknown')
                cleaned = True
                
            if cleaned:
                report['columns_cleaned'].append(col)
                
        final_missing = int(df.isna().sum().sum())
        report['missing_handled'] = int(initial_missing - final_missing)
        
        # Store cleaned dataframe
        cleaned_file_id = f"cleaned_{file_id}"
        data_store[cleaned_file_id] = df
        
        # Prepare final preview
        preview_html = df.head(10).to_html(classes="data-table final-table", index=False)
        
        # Added a small delay to allow front-end animations to finish properly
        time.sleep(1.5)
        
        return jsonify({
            'message': 'Data cleaned successfully',
            'cleaned_file_id': cleaned_file_id,
            'report': report,
            'preview': preview_html
        })
    except Exception as e:
        return jsonify({'error': f'Error cleaning data: {str(e)}'}), 500

@app.route('/download/<file_id>')
def download_file(file_id):
    """Download the cleaned dataset."""
    if file_id not in data_store:
        return jsonify({'error': 'File not found'}), 404
        
    df = data_store[file_id]
    
    output = io.StringIO()
    df.to_csv(output, index=False)
    output.seek(0)
    
    mem = io.BytesIO()
    mem.write(output.getvalue().encode('utf-8'))
    mem.seek(0)
    
    return send_file(
        mem,
        mimetype='text/csv',
        as_attachment=True,
        download_name=file_id.replace('.xlsx', '.csv').replace('.xls', '.csv')
    )

if __name__ == '__main__':
    app.run(debug=True, port=5000, use_reloader=False)
