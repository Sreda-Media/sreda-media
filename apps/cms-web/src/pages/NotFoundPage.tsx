import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Страница не найдена</h1>
      <Button asChild>
        <Link to="/">К контент-плану</Link>
      </Button>
    </div>
  );
}
