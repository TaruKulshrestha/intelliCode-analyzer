import React, { useRef } from 'react';
import { Button } from '@/components/ui/button';
import { Upload } from 'lucide-react';

export default function FileUpload({ onUpload, disabled }) {
  const fileInputRef = useRef(null);

  const handleFileChange = (event) => {
    const file = event.target.files?.[0];
    if (file) {
      onUpload(file);
    }
    // Reset input
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  return (
    <>
      <input
        ref={fileInputRef}
        type="file"
        accept=".py,.js,.ts,.java,.cpp,.c,.cs"
        onChange={handleFileChange}
        className="hidden"
        data-testid="file-input"
      />
      <Button
        variant="outline"
        onClick={() => fileInputRef.current?.click()}
        disabled={disabled}
        className="border-dashed"
        data-testid="upload-button"
      >
        <Upload className="mr-2 h-4 w-4" />
        Upload File
      </Button>
    </>
  );
}