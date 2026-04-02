#!/usr/bin/env python3
"""
SentinelGrid Dashboard Runner
Runs both backend (FastAPI) and frontend (React) servers simultaneously.

Usage:
    python run_dashboard.py
    
    # With custom ports
    python run_dashboard.py --backend-port 8000 --frontend-port 3000
    
    # Backend only
    python run_dashboard.py --backend-only
    
    # Frontend only
    python run_dashboard.py --frontend-only
"""

import subprocess
import sys
import os
import signal
import time
import argparse
from pathlib import Path

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

# Color codes for terminal output
class Colors:
    BACKEND = '\033[94m'  # Blue
    FRONTEND = '\033[92m'  # Green
    ERROR = '\033[91m'    # Red
    WARNING = '\033[93m'  # Yellow
    RESET = '\033[0m'     # Reset

class DashboardRunner:
    def __init__(self, backend_port=8000, frontend_port=3000):
        self.backend_port = backend_port
        self.frontend_port = frontend_port
        self.backend_process = None
        self.frontend_process = None
        self.project_root = Path(__file__).parent
        self.dashboard_dir = self.project_root / "dashboard"
        self.frontend_dir = self.dashboard_dir / "frontend"
        
    def check_dependencies(self):
        """Check if required dependencies are installed."""
        print(f"{Colors.WARNING}Checking dependencies...{Colors.RESET}")
        
        # Check Python packages
        try:
            import fastapi
            import uvicorn
            import psycopg2
            print(f"{Colors.FRONTEND}✓ Backend dependencies installed{Colors.RESET}")
        except ImportError as e:
            print(f"{Colors.ERROR}✗ Missing backend dependency: {e}{Colors.RESET}")
            print(f"{Colors.WARNING}Run: pip install fastapi uvicorn psycopg2-binary{Colors.RESET}")
            return False
        
        # Check Node.js and npm
        try:
            result = subprocess.run(['node', '--version'], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print(f"{Colors.FRONTEND}✓ Node.js installed: {result.stdout.strip()}{Colors.RESET}")
            else:
                print(f"{Colors.ERROR}✗ Node.js not found{Colors.RESET}")
                return False
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print(f"{Colors.ERROR}✗ Node.js not found. Please install Node.js{Colors.RESET}")
            return False
        
        # Check if frontend dependencies are installed
        node_modules = self.frontend_dir / "node_modules"
        if not node_modules.exists():
            print(f"{Colors.WARNING}⚠ Frontend dependencies not installed{Colors.RESET}")
            print(f"{Colors.WARNING}Run: cd dashboard/frontend && npm install{Colors.RESET}")
            return False
        
        # Check if react-scripts is installed
        react_scripts = node_modules / "react-scripts"
        if not react_scripts.exists():
            print(f"{Colors.WARNING}⚠ react-scripts not found in node_modules{Colors.RESET}")
            print(f"{Colors.WARNING}Run: cd dashboard/frontend && npm install react-scripts{Colors.RESET}")
            return False
        
        # Check if leaflet is installed
        leaflet = node_modules / "leaflet"
        react_leaflet = node_modules / "react-leaflet"
        if not leaflet.exists() or not react_leaflet.exists():
            print(f"{Colors.WARNING}⚠ Leaflet dependencies not found{Colors.RESET}")
            print(f"{Colors.WARNING}Run: cd dashboard/frontend && npm install leaflet react-leaflet{Colors.RESET}")
            return False
        
        print(f"{Colors.FRONTEND}✓ Frontend dependencies installed{Colors.RESET}")
        return True
    
    def check_database(self):
        """Check if database is accessible."""
        print(f"{Colors.WARNING}Checking database connection...{Colors.RESET}")
        
        try:
            import psycopg2
            conn = psycopg2.connect(
                host=os.getenv("DB_HOST", "localhost"),
                port=os.getenv("DB_PORT", "5432"),
                database=os.getenv("DB_NAME", "sentinelgrid"),
                user=os.getenv("DB_USER", "postgres"),
                password=os.getenv("DB_PASSWORD", "")
            )
            conn.close()
            print(f"{Colors.FRONTEND}✓ Database connection successful{Colors.RESET}")
            return True
        except psycopg2.OperationalError as e:
            error_msg = str(e)
            if "Connection refused" in error_msg or "No such file or directory" in error_msg:
                print(f"{Colors.WARNING}⚠ PostgreSQL server is not running{Colors.RESET}")
                print(f"{Colors.WARNING}To start PostgreSQL:{Colors.RESET}")
                print(f"{Colors.WARNING}  macOS: brew services start postgresql{Colors.RESET}")
                print(f"{Colors.WARNING}  Linux: sudo systemctl start postgresql{Colors.RESET}")
                print(f"{Colors.WARNING}  Or: pg_ctl -D /usr/local/var/postgres start{Colors.RESET}")
            else:
                print(f"{Colors.WARNING}⚠ Database connection failed: {e}{Colors.RESET}")
            print(f"{Colors.WARNING}Backend will start but API endpoints may fail{Colors.RESET}")
            return False
        except Exception as e:
            print(f"{Colors.WARNING}⚠ Database check failed: {e}{Colors.RESET}")
            print(f"{Colors.WARNING}Backend will start but API endpoints may fail{Colors.RESET}")
            return False
    
    def start_backend(self):
        """Start FastAPI backend server."""
        print(f"\n{Colors.BACKEND}{'='*60}{Colors.RESET}")
        print(f"{Colors.BACKEND}Starting Backend Server (FastAPI){Colors.RESET}")
        print(f"{Colors.BACKEND}Port: {self.backend_port}{Colors.RESET}")
        print(f"{Colors.BACKEND}API Docs: http://localhost:{self.backend_port}/docs{Colors.RESET}")
        print(f"{Colors.BACKEND}{'='*60}{Colors.RESET}\n")
        
        # Set environment variables if not already set
        env = os.environ.copy()
        env.setdefault("DB_HOST", "localhost")
        env.setdefault("DB_PORT", "5432")
        env.setdefault("DB_NAME", "sentinelgrid")
        env.setdefault("DB_USER", "postgres")
        env.setdefault("DB_PASSWORD", "")
        
        try:
            self.backend_process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "api:app", 
                 "--host", "0.0.0.0", "--port", str(self.backend_port),
                 "--reload"],
                cwd=self.dashboard_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                bufsize=1
            )
            
            # Print backend output
            def print_backend_output():
                for line in iter(self.backend_process.stdout.readline, ''):
                    if line:
                        print(f"{Colors.BACKEND}[BACKEND]{Colors.RESET} {line.rstrip()}")
            
            import threading
            backend_thread = threading.Thread(target=print_backend_output, daemon=True)
            backend_thread.start()
            
            # Wait a moment to check if process started successfully
            time.sleep(2)
            if self.backend_process.poll() is not None:
                print(f"{Colors.ERROR}Backend failed to start{Colors.RESET}")
                return False
            
            print(f"{Colors.FRONTEND}✓ Backend server started successfully{Colors.RESET}")
            return True
            
        except Exception as e:
            print(f"{Colors.ERROR}Failed to start backend: {e}{Colors.RESET}")
            return False
    
    def start_frontend(self):
        """Start React frontend development server."""
        print(f"\n{Colors.FRONTEND}{'='*60}{Colors.RESET}")
        print(f"{Colors.FRONTEND}Starting Frontend Server (React){Colors.RESET}")
        print(f"{Colors.FRONTEND}Port: {self.frontend_port}{Colors.RESET}")
        print(f"{Colors.FRONTEND}URL: http://localhost:{self.frontend_port}{Colors.RESET}")
        print(f"{Colors.FRONTEND}{'='*60}{Colors.RESET}\n")
        
        # Set environment variables
        env = os.environ.copy()
        env.setdefault("REACT_APP_API_BASE", f"http://localhost:{self.backend_port}/api/v1")
        # Note: No Mapbox token needed - using Leaflet + OpenStreetMap (free)
        
        # Determine npm command (npm or npm.cmd on Windows)
        npm_cmd = "npm.cmd" if sys.platform == "win32" else "npm"
        
        try:
            self.frontend_process = subprocess.Popen(
                [npm_cmd, "start"],
                cwd=self.frontend_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                bufsize=1
            )
            
            # Print frontend output
            def print_frontend_output():
                for line in iter(self.frontend_process.stdout.readline, ''):
                    if line:
                        print(f"{Colors.FRONTEND}[FRONTEND]{Colors.RESET} {line.rstrip()}")
            
            import threading
            frontend_thread = threading.Thread(target=print_frontend_output, daemon=True)
            frontend_thread.start()
            
            # Wait a moment to check if process started successfully
            time.sleep(3)
            if self.frontend_process.poll() is not None:
                print(f"{Colors.ERROR}Frontend failed to start{Colors.RESET}")
                return False
            
            print(f"{Colors.FRONTEND}✓ Frontend server started successfully{Colors.RESET}")
            return True
            
        except Exception as e:
            print(f"{Colors.ERROR}Failed to start frontend: {e}{Colors.RESET}")
            return False
    
    def cleanup(self):
        """Clean up processes on exit."""
        print(f"\n{Colors.WARNING}Shutting down servers...{Colors.RESET}")
        
        if self.frontend_process:
            try:
                self.frontend_process.terminate()
                self.frontend_process.wait(timeout=5)
                print(f"{Colors.FRONTEND}✓ Frontend server stopped{Colors.RESET}")
            except subprocess.TimeoutExpired:
                self.frontend_process.kill()
                print(f"{Colors.WARNING}Frontend server force killed{Colors.RESET}")
            except Exception as e:
                print(f"{Colors.ERROR}Error stopping frontend: {e}{Colors.RESET}")
        
        if self.backend_process:
            try:
                self.backend_process.terminate()
                self.backend_process.wait(timeout=5)
                print(f"{Colors.BACKEND}✓ Backend server stopped{Colors.RESET}")
            except subprocess.TimeoutExpired:
                self.backend_process.kill()
                print(f"{Colors.WARNING}Backend server force killed{Colors.RESET}")
            except Exception as e:
                print(f"{Colors.ERROR}Error stopping backend: {e}{Colors.RESET}")
    
    def run(self, backend_only=False, frontend_only=False):
        """Run both servers."""
        # Check dependencies
        if not self.check_dependencies():
            print(f"\n{Colors.ERROR}Please install missing dependencies before running{Colors.RESET}")
            return 1
        
        # Check database (only for backend)
        if not frontend_only:
            db_ok = self.check_database()
            if not db_ok:
                print(f"\n{Colors.WARNING}⚠ Continuing without database connection...{Colors.RESET}")
                print(f"{Colors.WARNING}Backend will start but API endpoints may fail{Colors.RESET}")
                print(f"{Colors.WARNING}See SETUP_GUIDE.md for PostgreSQL setup instructions{Colors.RESET}\n")
        
        # Setup signal handlers for graceful shutdown
        def signal_handler(sig, frame):
            print(f"\n{Colors.WARNING}Received interrupt signal{Colors.RESET}")
            self.cleanup()
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        success = True
        
        # Start backend
        if not frontend_only:
            if not self.start_backend():
                success = False
                if not backend_only:
                    print(f"{Colors.ERROR}Backend failed to start. Frontend will not start.{Colors.RESET}")
                    return 1
        
        # Start frontend
        if not backend_only:
            if not self.start_frontend():
                success = False
                if not frontend_only:
                    print(f"{Colors.WARNING}Frontend failed to start, but backend is running{Colors.RESET}")
        
        if not success:
            print(f"\n{Colors.ERROR}Some servers failed to start{Colors.RESET}")
            self.cleanup()
            return 1
        
        # Print summary
        print(f"\n{Colors.FRONTEND}{'='*60}{Colors.RESET}")
        print(f"{Colors.FRONTEND}✓ Dashboard is running!{Colors.RESET}")
        print(f"{Colors.FRONTEND}{'='*60}{Colors.RESET}")
        if not frontend_only:
            print(f"{Colors.BACKEND}Backend API: http://localhost:{self.backend_port}{Colors.RESET}")
            print(f"{Colors.BACKEND}API Docs: http://localhost:{self.backend_port}/docs{Colors.RESET}")
        if not backend_only:
            print(f"{Colors.FRONTEND}Frontend: http://localhost:{self.frontend_port}{Colors.RESET}")
        print(f"{Colors.WARNING}Press Ctrl+C to stop all servers{Colors.RESET}")
        print(f"{Colors.FRONTEND}{'='*60}{Colors.RESET}\n")
        
        # Keep running until interrupted
        try:
            while True:
                # Check if processes are still running
                if self.backend_process and self.backend_process.poll() is not None:
                    print(f"{Colors.ERROR}Backend process died unexpectedly{Colors.RESET}")
                    break
                if self.frontend_process and self.frontend_process.poll() is not None:
                    print(f"{Colors.ERROR}Frontend process died unexpectedly{Colors.RESET}")
                    break
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        
        self.cleanup()
        return 0


def main():
    parser = argparse.ArgumentParser(
        description="Run SentinelGrid Dashboard (Backend + Frontend)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_dashboard.py                    # Run both servers
  python run_dashboard.py --backend-only     # Run backend only
  python run_dashboard.py --frontend-only    # Run frontend only
  python run_dashboard.py -b 8001 -f 3001   # Custom ports
        """
    )
    
    parser.add_argument(
        '-b', '--backend-port',
        type=int,
        default=8000,
        help='Backend server port (default: 8000)'
    )
    
    parser.add_argument(
        '-f', '--frontend-port',
        type=int,
        default=3000,
        help='Frontend server port (default: 3000)'
    )
    
    parser.add_argument(
        '--backend-only',
        action='store_true',
        help='Run backend server only'
    )
    
    parser.add_argument(
        '--frontend-only',
        action='store_true',
        help='Run frontend server only'
    )
    
    args = parser.parse_args()
    
    runner = DashboardRunner(
        backend_port=args.backend_port,
        frontend_port=args.frontend_port
    )
    
    return runner.run(
        backend_only=args.backend_only,
        frontend_only=args.frontend_only
    )


if __name__ == "__main__":
    sys.exit(main())
