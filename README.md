# Bank PDF to Excel Converter

A modern web application that converts bank statement PDFs to Excel format with a clean, user-friendly interface.

## Features

- 🏦 **Multi-Bank Support**: Works with statements from major banks
- 📊 **Excel Format**: Clean, organized Excel spreadsheets with proper formatting
- ⚡ **Fast Processing**: Quick conversion in seconds using advanced PDF parsing
- 🔒 **Secure**: Files are processed locally on your machine
- 📱 **Responsive Design**: Works seamlessly on desktop and mobile devices
- 🎯 **Drag & Drop**: Simple file upload with drag and drop functionality

## Technology Stack

### Frontend
- **React 18** with TypeScript for type safety
- **Vite** as the build tool for fast development
- **React Dropzone** for file uploads
- **Axios** for API communication
- **Modern CSS** with responsive design

### Backend
- **Node.js** with Express server
- **PDF Parse** for extracting text from PDF files
- **XLSX** for generating Excel files
- **Multer** for handling file uploads
- **CORS** enabled for cross-origin requests

## Quick Start

### Prerequisites
- Node.js 18+ installed on your machine
- npm or yarn package manager

### Installation

1. **Clone or download this repository**
2. **Install dependencies:**
   ```bash
   npm install
   ```

3. **Start the backend server:**
   ```bash
   npm run server:dev
   ```

4. **Start the frontend development server (in a new terminal):**
   ```bash
   npm run dev
   ```

5. **Open your browser and navigate to:**
   ```
   http://localhost:3000
   ```

## Usage

1. **Upload PDF**: Drag and drop your bank statement PDF file or click to browse
2. **Convert**: Click the "Convert to Excel" button
3. **Download**: Once processed, download your Excel file automatically

## Supported Bank Statement Formats

The application uses intelligent parsing to handle various bank statement formats including:
- Standard transaction tables with dates, descriptions, and amounts
- Different date formats (DD/MM/YYYY, DD-MM-YYYY)
- Various currency formats and decimal separators
- Multiple bank statement layouts

## Project Structure

```
bank-pdf-to-excel/
├── src/                    # Frontend source code
│   ├── App.tsx            # Main React component
│   ├── App.css            # Styling
│   ├── main.tsx           # React entry point
│   └── index.css          # Global styles
├── server/                 # Backend source code
│   └── index.js           # Express server
├── public/                 # Static assets
├── package.json           # Dependencies and scripts
├── vite.config.ts         # Vite configuration
├── tsconfig.json          # TypeScript configuration
└── README.md              # This file
```

## Available Scripts

- `npm run dev` - Start frontend development server
- `npm run build` - Build frontend for production
- `npm run server` - Start backend server
- `npm run server:dev` - Start backend with auto-reload
- `npm run lint` - Run ESLint
- `npm run preview` - Preview production build

## API Endpoints

### POST /api/convert
Converts a PDF bank statement to Excel format.

**Request:**
- Method: POST
- Content-Type: multipart/form-data
- Body: PDF file as form data with key 'pdf'

**Response:**
```json
{
  "success": true,
  "message": "Successfully converted X transactions to Excel format",
  "downloadUrl": "/downloads/bank-statement-timestamp.xlsx"
}
```

### GET /api/health
Health check endpoint to verify server status.

## Configuration

### Environment Variables
You can create a `.env` file in the root directory to customize:

```env
PORT=5000                    # Backend server port
VITE_API_URL=http://localhost:5000  # API base URL
```

### Proxy Configuration
The frontend is configured to proxy API requests to the backend server. See `vite.config.ts` for proxy settings.

## Development

### Adding New Bank Formats
To support additional bank statement formats, modify the parsing logic in `server/index.js`:

1. Add new regex patterns in the `parseTransactionLine` function
2. Update the `extractTransactions` function for format-specific logic
3. Test with sample statements from the target bank

### Customizing Excel Output
Modify the Excel generation code in `server/index.js` to:
- Add additional columns
- Change formatting and styling
- Include summary statistics
- Add charts or graphs

## Troubleshooting

### Common Issues

**PDF parsing fails:**
- Ensure the PDF contains selectable text (not just images)
- Check that the PDF is not password protected
- Verify the bank statement follows a standard format

**File upload errors:**
- Check that the file is actually a PDF
- Ensure file size is reasonable (< 10MB recommended)
- Verify server has write permissions for uploads/downloads directories

**TypeScript errors during development:**
- Run `npm install` to ensure all dependencies are installed
- Check that TypeScript configuration is correct

## Python Backend (tabula-py) Setup

If you want to use the Python backend with tabula-py for PDF-to-Excel conversion:

### Prerequisites
- Python 3.8+
- Java (required by tabula-py)

### Install Java
- **Windows/Mac:** Download and install from [Oracle](https://www.oracle.com/java/technologies/downloads/) or [OpenJDK](https://adoptopenjdk.net/). Make sure `java` is in your PATH.
- **Linux:**
  ```bash
  sudo apt update
  sudo apt install default-jre
  ```
- **Docker:** Add `RUN apt-get update && apt-get install -y default-jre` to your Dockerfile.

### Install Python dependencies
```bash
pip install flask flask-cors pandas tabula-py openpyxl
```

### Start the Python backend
```bash
python server.py
```

### Start the frontend (in a new terminal)
```bash
npm run dev
```

### Usage
- Go to http://localhost:3000
- Upload a PDF and convert as before

**Note:** The frontend is already configured to talk to the Python backend on port 5000. No code changes are needed.

If you deploy to a server, make sure Java is installed there as well.

---

Made with ❤️ for easier financial data management
