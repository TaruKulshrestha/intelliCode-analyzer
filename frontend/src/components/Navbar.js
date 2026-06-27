import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Code2, History, FolderKanban } from 'lucide-react';

export default function Navbar() {
  const location = useLocation();

  return (
    <nav className="border-b border-border bg-background/80 backdrop-blur-md sticky top-0 z-50" data-testid="navbar">
      <div className="max-w-[1920px] mx-auto px-4 lg:px-6">
        <div className="flex items-center justify-between h-16">
          <Link to="/" className="flex items-center gap-2" data-testid="nav-logo">
            <div className="w-8 h-8 bg-primary rounded-sm flex items-center justify-center">
              <Code2 className="w-5 h-5 text-black" />
            </div>
            <span className="text-lg font-bold">IntelliCode</span>
          </Link>

          <div className="flex items-center gap-2">
            <Link to="/">
              <Button
                variant={location.pathname === '/' ? 'default' : 'ghost'}
                size="sm"
                className={location.pathname === '/' ? 'bg-primary text-black hover:bg-primary/90' : ''}
                data-testid="nav-analyze"
              >
                <Code2 className="mr-2 h-4 w-4" />
                Analyze
              </Button>
            </Link>
            <Link to="/projects">
              <Button
                variant={location.pathname.startsWith('/projects') ? 'default' : 'ghost'}
                size="sm"
                className={location.pathname.startsWith('/projects') ? 'bg-primary text-black hover:bg-primary/90' : ''}
                data-testid="nav-projects"
              >
                <FolderKanban className="mr-2 h-4 w-4" />
                Projects
              </Button>
            </Link>
            <Link to="/history">
              <Button
                variant={location.pathname === '/history' ? 'default' : 'ghost'}
                size="sm"
                className={location.pathname === '/history' ? 'bg-primary text-black hover:bg-primary/90' : ''}
                data-testid="nav-history"
              >
                <History className="mr-2 h-4 w-4" />
                History
              </Button>
            </Link>
          </div>
        </div>
      </div>
    </nav>
  );
}