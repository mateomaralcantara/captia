"use server";

import { revalidatePath } from "next/cache";
import { connectRequest } from "@/lib/connect";

type Reply = { message?: string; secret?: string; error?: boolean };

export async function connectAction(org: string, _previous: Reply, form: FormData): Promise<Reply> {
  try {
    const response = await connectRequest(org, {
      action: form.get("action"),
      name: form.get("name"),
      device: form.get("device"),
      job: form.get("job"),
    });
    revalidatePath("/");
    revalidatePath("/equipos");
    return response.secret ? { secret: response.secret } : { message: "Solicitud registrada." };
  } catch (error) {
    return { error: true, message: error instanceof Error ? error.message : "CAPTIA CONNECT no está disponible." };
  }
}
