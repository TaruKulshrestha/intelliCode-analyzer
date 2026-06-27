import React, { useRef, useState } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { API } from '@/App';
import Navbar from '@/components/Navbar';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Archive, Github, Loader2, FolderKanban } from 'lucide-react';

export default function ProjectAnalyze() {
  const navigate = useNavigate();
  const zipInputRef = useRef(null);
  const [githubUrl, setGithubUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [loadingSource, setLoadingSource] = useState(null);

  const handleZipUpload = async (file) => {
    if (!file.name.toLowerCase().endsWith('.zip')) {
      toast.error('Please upload a .zip archive');
      return;
    }

    setLoading(true);
    setLoadingSource('zip');
    try {
      const formData = new FormData();
      formData.append('file', file);
      const response = await axios.post(`${API}/projects/analyze/zip`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      toast.success(`Analyzed ${response.data.total_files_analyzed} files`);
      navigate(`/projects/${response.data.id}`);
    } catch (error) {
      console.error('Zip project analysis error:', error);
      toast.error(error.response?.data?.detail || 'Project analysis failed');
    } finally {
      setLoading(false);
      setLoadingSource(null);
      if (zipInputRef.current) zipInputRef.current.value = '';
    }
  };

  const handleGithubAnalyze = async () => {
    const url = githubUrl.trim();
    if (!url) {
      toast.error('Enter a GitHub repository URL');
      return;
    }

    setLoading(true);
    setLoadingSource('github');
    try {
      const response = await axios.post(`${API}/projects/analyze/github`, { url });
      toast.success(`Analyzed ${response.data.total_files_analyzed} files from ${response.data.name}`);
      navigate(`/projects/${response.data.id}`);
    } catch (error) {
      console.error('GitHub project analysis error:', error);
      toast.error(error.response?.data?.detail || 'GitHub analysis failed');
    } finally {
      setLoading(false);
      setLoadingSource(null);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      <Navbar />

      <div className="grid-bg min-h-[calc(100vh-64px)]">
        <div className="max-w-4xl mx-auto p-4 lg:p-6">
          <div className="mb-8">
            <h1 className="text-4xl font-bold tracking-tight mb-2" data-testid="project-analyze-title">
              Project <span className="text-primary">Analysis</span>
            </h1>
            <p className="text-sm text-muted-foreground">
              Upload a zip or paste a GitHub URL to scan source files and optional dependency manifests
              (requirements.txt, package.json, lockfiles, docker-compose).
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Card className="p-6 border-border/40 space-y-4" data-testid="zip-upload-card">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-sm bg-primary/10 flex items-center justify-center">
                  <Archive className="w-5 h-5 text-primary" />
                </div>
                <div>
                  <h2 className="text-lg font-semibold">Zip upload</h2>
                  <p className="text-xs text-muted-foreground">Analyze up to 300 supported files</p>
                </div>
              </div>
              <p className="text-sm text-muted-foreground">
                Skips node_modules, .git, build artifacts, and unsupported extensions automatically.
              </p>
              <input
                ref={zipInputRef}
                type="file"
                accept=".zip"
                className="hidden"
                data-testid="project-zip-input"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleZipUpload(file);
                }}
              />
              <Button
                variant="outline"
                className="w-full border-dashed"
                disabled={loading}
                onClick={() => zipInputRef.current?.click()}
                data-testid="project-zip-button"
              >
                {loading && loadingSource === 'zip' ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Scanning archive...
                  </>
                ) : (
                  <>
                    <Archive className="mr-2 h-4 w-4" />
                    Upload .zip
                  </>
                )}
              </Button>
            </Card>

            <Card className="p-6 border-border/40 space-y-4" data-testid="github-upload-card">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-sm bg-primary/10 flex items-center justify-center">
                  <Github className="w-5 h-5 text-primary" />
                </div>
                <div>
                  <h2 className="text-lg font-semibold">GitHub URL</h2>
                  <p className="text-xs text-muted-foreground">Public repos only</p>
                </div>
              </div>
              <Input
                placeholder="https://github.com/owner/repo"
                value={githubUrl}
                onChange={(e) => setGithubUrl(e.target.value)}
                disabled={loading}
                data-testid="github-url-input"
              />
              <Button
                className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                disabled={loading}
                onClick={handleGithubAnalyze}
                data-testid="github-analyze-button"
              >
                {loading && loadingSource === 'github' ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Fetching repository...
                  </>
                ) : (
                  <>
                    <Github className="mr-2 h-4 w-4" />
                    Analyze from GitHub
                  </>
                )}
              </Button>
            </Card>
          </div>

          <Card className="mt-6 p-4 border-border/40 bg-accent/20" data-testid="supported-languages">
            <div className="flex items-start gap-3">
              <FolderKanban className="w-5 h-5 text-primary mt-0.5 shrink-0" />
              <div className="text-sm text-muted-foreground space-y-1">
                <p>
                  <span className="text-foreground font-medium">Supported:</span>{' '}
                  Python, JavaScript, TypeScript, Java, Go, C#, C/C++
                </p>
                <p>Results include an aggregate health score, language breakdown, worst files, and cross-file issue groups.</p>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
