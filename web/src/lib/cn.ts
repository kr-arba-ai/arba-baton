import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// 우리가 더한 글자 크기 이름을 알려 준다. 모르면 `text-2xs`를 글자 색으로 보고 다른 색 클래스와 부딪친다고 지운다.
const merge = extendTailwindMerge({ extend: { theme: { text: ["2xs"] } } });

export const cn = (...classes: ClassValue[]) => merge(clsx(classes));
