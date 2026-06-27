import React, { useState, useEffect } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import axios from 'axios';
import { Toaster } from '@/components/ui/sonner';
import Dashboard from '@/pages/Dashboard';
import History from '@/pages/History';
import ProjectAnalyze from '@/pages/ProjectAnalyze';
import ProjectDashboard from '@/pages/ProjectDashboard';
import { configureApiClient } from '@/lib/api';
import '@/App.css';

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

configureApiClient(axios);

export default function App() {
  return (
    <>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/history" element={<History />} />
          <Route path="/projects" element={<ProjectAnalyze />} />
          <Route path="/projects/:projectId" element={<ProjectDashboard />} />
        </Routes>
      </BrowserRouter>
      <Toaster position="top-right" theme="dark" />
    </>
  );
}