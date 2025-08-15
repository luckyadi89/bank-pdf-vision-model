import { useState, useCallback } from 'react'
import { useDropzone } from 'react-dropzone'
import axios from 'axios'
import './App.css'

interface ConversionResult {
  success: boolean
  message: string
  downloadUrl?: string
}

function App() {
  const [file, setFile] = useState<File | null>(null)
  const [converting, setConverting] = useState(false)
  const [result, setResult] = useState<ConversionResult | null>(null)

  const onDrop = useCallback((acceptedFiles: File[]) => {
    if (acceptedFiles.length > 0) {
      setFile(acceptedFiles[0])
      setResult(null)
    }
  }, [])

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/pdf': ['.pdf']
    },
    multiple: false
  })

  const handleConvert = async () => {
    if (!file) return

    setConverting(true)
    const formData = new FormData()
    formData.append('pdf', file)

    try {
      const response = await axios.post<ConversionResult>('/api/convert', formData, {
        headers: {
          'Content-Type': 'multipart/form-data'
        }
      })
      setResult(response.data)
    } catch (error) {
      setResult({
        success: false,
        message: 'Conversion failed. Please try again.'
      })
    } finally {
      setConverting(false)
    }
  }

  const handleDownload = () => {
    if (result?.downloadUrl) {
      const link = document.createElement('a')
      link.href = result.downloadUrl
      link.download = 'bank-statement.xlsx'
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
    }
  }

  return (
    <div className="App">
      <header className="App-header">
        <h1>Bank PDF to Excel Converter</h1>
        <p>Convert your bank statement PDFs to Excel format</p>
      </header>

      <main className="App-main">
        <div className="upload-section">
          <div {...getRootProps()} className={`dropzone ${isDragActive ? 'active' : ''}`}>
            <input {...getInputProps()} />
            {isDragActive ? (
              <p>Drop the PDF file here...</p>
            ) : (
              <div className="dropzone-content">
                <div className="upload-icon">📁</div>
                <p>Drag & drop a PDF file here, or click to select</p>
                <small>Only PDF files are accepted</small>
              </div>
            )}
          </div>

          {file && (
            <div className="file-info">
              <h3>Selected File:</h3>
              <p>{file.name} ({(file.size / 1024 / 1024).toFixed(2)} MB)</p>
              <button 
                onClick={handleConvert} 
                disabled={converting}
                className="convert-btn"
              >
                {converting ? 'Converting...' : 'Convert to Excel'}
              </button>
            </div>
          )}
        </div>

        {result && (
          <div className={`result ${result.success ? 'success' : 'error'}`}>
            <h3>{result.success ? 'Success!' : 'Error'}</h3>
            <p>{result.message}</p>
            {result.success && result.downloadUrl && (
              <button onClick={handleDownload} className="download-btn">
                Download Excel File
              </button>
            )}
          </div>
        )}

        <div className="features">
          <h2>Features</h2>
          <div className="feature-grid">
            <div className="feature">
              <h3>🏦 Multi-Bank Support</h3>
              <p>Works with statements from major banks</p>
            </div>
            <div className="feature">
              <h3>📊 Excel Format</h3>
              <p>Clean, organized Excel spreadsheets</p>
            </div>
            <div className="feature">
              <h3>⚡ Fast Processing</h3>
              <p>Quick conversion in seconds</p>
            </div>
            <div className="feature">
              <h3>🔒 Secure</h3>
              <p>Your files are processed locally</p>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}

export default App
