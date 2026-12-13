export function hasPermission(membership, requiredPermission) {
  if (!requiredPermission || membership?.role === "owner") {
    return true;
  }

  const permissions = membership?.permissions ?? [];
  const resource = requiredPermission.split(":", 1)[0];

  return (
    permissions.includes("*")
    || permissions.includes(requiredPermission)
    || permissions.includes(`${resource}:*`)
    || permissions.includes(resource)
  );
}
