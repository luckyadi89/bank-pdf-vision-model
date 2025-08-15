<!-- Use this file to provide workspace-specific custom instructions to Copilot. For more details, visit https://code.visualstudio.com/docs/copilot/copilot-customization#_use-a-githubcopilotinstructionsmd-file -->

# Bank PDF to Excel Converter - Copilot Instructions

This is a full-stack web application that converts bank statement PDFs to Excel format.

## Project Structure
- **Frontend**: React with TypeScript using Vite as build tool
- **Backend**: Node.js with Express server
- **Key Libraries**: 
  - `pdf-parse` for PDF text extraction
  - `xlsx` for Excel file generation
  - `react-dropzone` for file uploads
  - `multer` for handling multipart/form-data

## Architecture
- Frontend runs on port 3000 (development)
- Backend API runs on port 5000
- Vite proxy configured to forward `/api/*` requests to backend

## Development Guidelines
- Use TypeScript for type safety
- Follow React functional component patterns with hooks
- Implement proper error handling for file processing
- Ensure responsive design for mobile compatibility
- Use modern CSS with flexbox/grid for layouts

## Key Features
- Drag-and-drop PDF upload
- Real-time conversion feedback
- Automatic Excel file download
- Multi-bank statement format support
- Clean, responsive UI design

## Code Quality
- Use meaningful variable names
- Add proper TypeScript types
- Include error boundaries for React components
- Implement proper file cleanup on server
- Use environment variables for configuration
