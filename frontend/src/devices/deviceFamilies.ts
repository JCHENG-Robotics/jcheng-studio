import type { DeviceEntry } from "../api/types";
import armPi from "./images/armpi-ultra.jpg";
import piper from "./images/piper-x.jpg";
import mobileRobot from "./images/dual-arm-mobile.webp";

interface Variant {
  label: string;
  description: string;
  device: DeviceEntry | null;
}

export interface DeviceFamily {
  id: string;
  name: string;
  image?: string;
  illustration?: boolean;
  variants: Variant[];
}

// Group only known catalog IDs. A preview has no device, route or console ID.
export function deviceFamilies(devices: DeviceEntry[]): DeviceFamily[] {
  const remaining = new Map(devices.map((device) => [device.id, device]));
  const families: DeviceFamily[] = [];
  const armPiEntry = remaining.get("hiwonder.armpi-ultra");
  if (armPiEntry) {
    families.push({
      id: armPiEntry.id,
      name: armPiEntry.display_name,
      image: armPi,
      variants: [{ label: "单臂 + 底盘", description: "5 自由度机械臂，配备夹爪", device: armPiEntry }],
    });
    remaining.delete(armPiEntry.id);
  }

  const arm = remaining.get("agilex.piper-x");
  const hand = remaining.get("agilex.piper-x-dexhand021s");
  const thor = remaining.get("agilex.piper-x-thor");
  if (arm || hand || thor) {
    const variants: Variant[] = [];
    if (arm) {
      variants.push({
        label: "单臂 + 夹爪",
        description: arm.accessories.find((item) => item.id === "agilex.agx-gripper")?.display_name ?? "平行夹爪",
        device: arm,
      });
      remaining.delete(arm.id);
    }
    if (thor) {
      variants.push({ label: "双臂", description: "Thor · ums-piper", device: thor });
      remaining.delete(thor.id);
    } else {
      variants.push({ label: "双臂", description: "两台 PiPER X", device: null });
    }
    if (hand) {
      variants.push({
        label: "单臂 + 灵巧手",
        description: hand.display_name.replace(/^AgileX PiPER X \+ /, ""),
        device: hand,
      });
      remaining.delete(hand.id);
    }
    families.push({
      id: "agilex.piper-x",
      name: arm?.display_name ?? "AgileX PiPER X",
      image: piper,
      variants,
    });
  }

  const agx = remaining.get("rokae.ar5");
  if (agx) {
    families.push({
      id: agx.id,
      name: agx.display_name,
      image: mobileRobot,
      illustration: true,
      variants: [{ label: "双臂 + 底盘", description: "ERCS 管理夹爪、机身与头部", device: agx }],
    });
    remaining.delete(agx.id);
  }

  for (const device of remaining.values()) {
    families.push({
      id: device.id,
      name: device.display_name,
      variants: [{ label: device.model || device.display_name, description: device.vendor, device }],
    });
  }
  return families;
}
