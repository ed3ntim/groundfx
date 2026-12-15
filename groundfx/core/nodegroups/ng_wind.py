# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Shared horizontal wind in local coordinates. Zero speed is calm."""

SPEED = "Wind Speed"
ANGLE = "Wind Direction"


def interface(b):
    b.input(SPEED, "NodeSocketFloat", default=0.0, min=0.0, max=40.0,
            description="Horizontal air speed in metres per second")
    b.input(ANGLE, "NodeSocketFloat", default=0.0, subtype="ANGLE",
            description="Blows towards local +X at zero, +Y at 90 degrees")


def direction(g, angle):
    return g.vec(g.math("COSINE", angle), g.math("SINE", angle), 0.0)


def velocity(g, get):
    return direction(g, get(ANGLE)) * get(SPEED)
